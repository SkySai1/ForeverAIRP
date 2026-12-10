import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs
from unittest.mock import patch

from foreverairp import asr_model, network, plan
from foreverairp.providers import ChatGPTPlan, CompatibleServer


class _Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.requests.append((self.command, self.path, self.headers, body))
        code, headers, data = self.server.routes.get(self.path, (404, {}, b""))
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_CONNECT = reply


@unittest.skipUnless(sys.platform == "win32", "Windows system proxy")
class SystemProxyTests(unittest.TestCase):
    def endpoint(self):
        server = self.enterContext(HTTPServer(("127.0.0.1", 0), _Endpoint))
        server.routes = {}
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        from foreverairp import winhttp
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("FOREVERAIRP_PROXY_MODE", None)
        self.proxy = self.endpoint()
        self.process_proxies = self.enterContext(patch.object(network, "getproxies_environment", return_value={}))
        native_open = winhttp._open

        def open_session(agent, access, name, bypass, flags):
            # Substitute a real loopback proxy only at the Windows session boundary.
            self.assertEqual((access, name, bypass), (winhttp.WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, None, None))
            return native_open(agent, 3, f"127.0.0.1:{self.proxy.server_port}", None, flags)

        self.sessions = self.enterContext(patch.object(winhttp, "_open", side_effect=open_session))

    def test_inherited_http_proxy_cannot_replace_the_windows_proxy(self):
        inherited = self.endpoint()
        self.process_proxies.return_value = {"http": f"http://127.0.0.1:{inherited.server_port}"}
        url = "http://models.example.invalid/v1"
        self.proxy.routes[url + "/models"] = (200, {}, b'{"data":[{"id":"system"}]}')
        self.assertEqual(CompatibleServer(url).models(), [("system", "system")])
        self.assertFalse(inherited.requests)
        self.sessions.assert_called_once()

    def test_inherited_https_proxy_cannot_replace_the_windows_tunnel(self):
        inherited = self.endpoint()
        target = "models.example.invalid:443"
        self.process_proxies.return_value = {"https": f"http://127.0.0.1:{inherited.server_port}"}
        self.proxy.routes[target] = (407, {}, b"")
        with self.assertRaisesRegex(ValueError, "Прокси.*407"):
            CompatibleServer("https://models.example.invalid").models()
        self.assertEqual(self.proxy.requests[0][:2], ("CONNECT", target))
        self.assertFalse(inherited.requests)

    def test_inherited_no_proxy_cannot_skip_the_windows_route(self):
        self.process_proxies.return_value = {"no": "*"}
        url = "http://models.example.invalid/v1"
        self.proxy.routes[url + "/models"] = (200, {}, b'{"data":[]}')
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("unexpected direct request")):
            self.assertEqual(CompatibleServer(url).models(), [])
        self.assertEqual(self.proxy.requests[0][:2], ("GET", url + "/models"))

    def test_server_catalog_and_utf8_completion_use_windows_for_their_scheme(self):
        os.environ["FOREVERAIRP_PROXY_MODE"] = "environment"
        self.process_proxies.return_value = {"no": "bypass.invalid", "https": "http://127.0.0.1:1"}
        url = "http://models.example.invalid/v1"
        self.proxy.routes[url + "/models"] = (200, {}, b'{"data":[{"id":"local"}]}')
        self.proxy.routes[url + "/chat/completions"] = (200, {}, b'{"choices":[{"message":{"content":"hi"}}]}')
        server = CompatibleServer(url, "test-key")
        self.assertEqual(server.models(), [("local", "local")])
        self.assertEqual(server.complete("local", "translate", "Привет"), "hi")
        get, post = self.proxy.requests
        self.assertEqual(get[:2], ("GET", url + "/models"))
        self.assertEqual(post[:2], ("POST", url + "/chat/completions"))
        self.assertEqual(post[2]["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(post[3])["messages"][-1]["content"], "Привет")
        self.assertEqual(self.sessions.call_count, 2)

    def test_chatgpt_stream_and_oauth_refresh_use_the_proxy(self):
        url = "http://account.example.invalid"
        self.proxy.routes[url + "/token"] = (200, {}, b'{"access_token":"renewed"}')
        stream = (b'data: {"type":"response.output_text.delta","delta":"hello"}\n\n'
                  b'data: {"type":"response.completed"}\n\n')
        self.proxy.routes[url + "/responses"] = (200, {"Content-Type": "text/event-stream"}, stream)
        with patch.object(plan, "TOKEN_URL", url + "/token"), patch.object(ChatGPTPlan, "URL", url):
            tokens = plan.exchange({"grant_type": "refresh_token", "refresh_token": "test-token"})
            provider = ChatGPTPlan(SimpleNamespace(token=lambda: tokens["access_token"]))
            self.assertEqual(provider.complete("model", "instr", "user"), "hello")
        refresh, complete = self.proxy.requests
        self.assertEqual(parse_qs(refresh[3])[b"refresh_token"], [b"test-token"])
        self.assertEqual(complete[2]["Accept"], "text/event-stream")
        self.assertEqual(complete[2]["Authorization"], "Bearer renewed")

    def test_credentialed_redirect_never_sends_the_key_to_its_target(self):
        url = "http://models.example.invalid/v1"
        self.proxy.routes[url + "/models"] = (302, {"Location": "http://other.example.invalid/"}, b"")
        with self.assertRaisesRegex(ValueError, "302"):
            CompatibleServer(url, "test-key").models()
        self.assertEqual([r[1] for r in self.proxy.requests], [url + "/models"])

    def test_asr_redirect_reselects_the_proxy_and_preserves_signed_url_and_bytes(self):
        self.process_proxies.return_value = {"no": "cdn.example.invalid"}
        origin, cdn = self.proxy, self.endpoint()
        base = "http://files.example.invalid/rev"
        signed = "http://cdn.example.invalid/blob%2Fdata?signature=a%2Bb%3D&part=1"
        data = bytes(range(256)) * 1500
        origin.routes[base + "/model.bin"] = (302, {"Location": signed}, b"")
        cdn.routes[signed] = (200, {}, data)
        open_session = self.sessions.side_effect

        def switch_proxy(*args):
            session = open_session(*args)
            self.proxy = cdn
            return session

        self.sessions.side_effect = switch_proxy
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files = {"model.bin": (len(data), hashlib.sha256(data).hexdigest())}
        with patch.object(asr_model, "MODEL_URL", base), patch.object(asr_model, "MODEL_FILES", files):
            folder = asr_model.download_asr_model(directory, threading.Event(), lambda _: None)
        self.assertEqual((folder / "model.bin").read_bytes(), data)
        self.assertEqual([r[1] for r in origin.requests], [base + "/model.bin"])
        self.assertEqual([r[1] for r in cdn.requests], [signed])

    def test_loopback_server_stays_direct_with_an_explicit_proxy(self):
        direct = self.endpoint()
        direct.routes["/v1/models"] = (200, {}, b'{"data":[{"id":"on-device"}]}')
        self.process_proxies.return_value = {"http": f"http://127.0.0.1:{self.proxy.server_port}"}
        for mode in ("system", "environment"):
            os.environ["FOREVERAIRP_PROXY_MODE"] = mode
            for host in ("127.0.0.1", "localhost"):
                with self.subTest(mode=mode, host=host):
                    client = CompatibleServer(f"http://{host}:{direct.server_port}/v1")
                    self.assertEqual(client.models(), [("on-device", "on-device")])
        self.assertEqual([r[1] for r in direct.requests], ["/v1/models"] * 4)
        self.sessions.assert_not_called()
        self.assertFalse(self.proxy.requests)

    def test_matching_no_proxy_uses_direct_connection(self):
        os.environ["FOREVERAIRP_PROXY_MODE"] = "environment"
        direct = self.endpoint()
        direct.routes["/models"] = (200, {}, b'{"data":[]}')
        self.process_proxies.return_value = {"no": ".internal.invalid"}
        resolve = socket.getaddrinfo
        with patch.object(socket, "getaddrinfo", side_effect=lambda host, *a: resolve("127.0.0.1", *a)):
            self.assertEqual(CompatibleServer(f"http://models.internal.invalid:{direct.server_port}").models(), [])
        self.assertEqual([r[1] for r in direct.requests], ["/models"])
        self.sessions.assert_not_called()

    def test_remote_ipv6_literal_keeps_its_port_through_the_proxy(self):
        url = "http://[2001:db8::1]:8080/v1"
        self.proxy.routes[url + "/models"] = (200, {}, b'{"data":[]}')
        self.assertEqual(CompatibleServer(url).models(), [])
        self.assertEqual(self.proxy.requests[0][1], url + "/models")

    def test_proxy_authentication_failure_can_be_retried(self):
        url = "http://models.example.invalid/models"
        self.proxy.routes[url] = (407, {}, b"private response")
        client = CompatibleServer("http://models.example.invalid", "private-key")
        with self.assertRaisesRegex(ValueError, "Прокси.*407") as error:
            client.models()
        self.assertNotIn("private", str(error.exception))
        self.proxy.routes[url] = (200, {}, b'{"data":[]}')
        self.assertEqual(client.models(), [])

    def test_https_uses_connect_and_keeps_origin_token_out_of_the_tunnel_request(self):
        self.proxy.routes["models.example.invalid:443"] = (407, {}, b"")
        with self.assertRaisesRegex(ValueError, "Прокси.*407"):
            CompatibleServer("https://models.example.invalid", "private-key").models()
        self.assertTrue(self.proxy.requests)
        for method, target, headers, body in self.proxy.requests:
            self.assertEqual((method, target, body), ("CONNECT", "models.example.invalid:443", b""))
            self.assertIsNone(headers.get("Authorization"))

    def test_explicit_environment_proxy_and_its_credentials_apply_only_to_the_first_hop(self):
        direct = self.endpoint()
        direct.routes["/download"] = (200, {}, b"model")
        self.proxy.routes["http://download.example.invalid/start"] = (
            302, {"Location": f"http://127.0.0.1:{direct.server_port}/download"}, b"")
        proxy = f"http://user:test@127.0.0.1:{self.proxy.server_port}"
        self.process_proxies.return_value = {"http": proxy}
        with patch.dict(os.environ, {"FOREVERAIRP_PROXY_MODE": "environment", "http_proxy": proxy, "no_proxy": ""}):
            with network.open_url("http://download.example.invalid/start", timeout=2) as response:
                self.assertEqual(response.read(), b"model")
        self.sessions.assert_not_called()
        self.assertTrue(self.proxy.requests[0][2]["Proxy-Authorization"])
        self.assertIsNone(direct.requests[0][2]["Proxy-Authorization"])

    def test_rejected_https_environment_proxy_reports_authentication_error(self):
        target = "models.example.invalid:443"
        self.proxy.routes[target] = (407, {}, b"")
        proxy = f"http://127.0.0.1:{self.proxy.server_port}"
        self.process_proxies.return_value = {"https": proxy}
        with patch.dict(os.environ, {"FOREVERAIRP_PROXY_MODE": "environment", "https_proxy": proxy, "no_proxy": ""}):
            with self.assertRaisesRegex(ValueError, "Прокси.*407"):
                CompatibleServer("https://models.example.invalid").models()
        self.assertEqual(self.proxy.requests[0][:2], ("CONNECT", target))
        self.sessions.assert_not_called()
