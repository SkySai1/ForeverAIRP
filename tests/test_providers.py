import io
import json
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import Mock, patch

from foreverairp.providers import ChatGPTPlan, CompatibleServer, read_json, request, response_text
from foreverairp.settings import Settings


def response(data):
    return io.BytesIO(json.dumps(data).encode())


def stream(*events):
    return io.BytesIO(b"".join(b"data: " + json.dumps(event).encode() + b"\r\n\r\n" for event in events))


class ProviderTests(unittest.TestCase):
    def test_server_models_use_configured_url_key_and_order(self):
        data = {"data": [{"id": "second"}, None, {"b": "ignored"}, {"id": "first"}]}
        with patch("foreverairp.providers.request", return_value=response(data)) as http:
            self.assertEqual(CompatibleServer("http://server/v1/", "key").models(), [("second", "second"), ("first", "first")])
        http.assert_called_once_with("http://server/v1/models", token="key")

    def test_server_chat_sends_separate_roles_and_reads_selected_model(self):
        with patch("foreverairp.providers.request", return_value=response({"choices": [{"message": {"content": "oui"}}]})) as http:
            self.assertEqual(CompatibleServer("http://localhost/v1").complete("my-model", "translate", "Ready?"), "oui")
        self.assertEqual(http.call_args.args[0], "http://localhost/v1/chat/completions")
        self.assertEqual(json.loads(http.call_args.kwargs["data"]), {
            "model": "my-model", "messages": [{"role": "system", "content": "translate"}, {"role": "user", "content": "Ready?"}]})

    def test_missing_completion_and_invalid_catalog_raise_clear_errors(self):
        with patch("foreverairp.providers.request", side_effect=[response({"choices": []}), response({})]):
            provider = CompatibleServer("http://server")
            with self.assertRaisesRegex(ValueError, "сообщение"):
                provider.complete("m", "i", "t")
            with self.assertRaisesRegex(ValueError, "список"):
                provider.models()

    def test_http_errors_do_not_echo_keys_or_server_bodies(self):
        for code in (401, 403, 429, 500):
            with self.subTest(code=code), patch("foreverairp.providers.build_opener") as opener:
                opener.return_value.open.side_effect = HTTPError("http://server/v1", code, "", {}, io.BytesIO(b"private"))
                with self.assertRaisesRegex(ValueError, str(code)) as error:
                    request("http://server/v1", token="secret")
                self.assertNotIn("secret", str(error.exception))
                self.assertNotIn("private", str(error.exception))

    def test_connection_errors_are_bounded_and_explained(self):
        with patch("foreverairp.providers.build_opener") as opener:
            opener.return_value.open.side_effect = URLError("unavailable")
            with self.assertRaisesRegex(ValueError, "соединение"):
                request("http://server/v1")
            self.assertLessEqual(opener.return_value.open.call_args.kwargs["timeout"], 60)

    def test_server_url_validation_is_specific_to_server_mode(self):
        for url in ("file:///tmp", "http://host:invalid/v1", "http://user:pass@host", "http://host/v1?x=y"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "URL"):
                Settings(base_url=url).validate()
            Settings(provider="chatgpt", base_url=url).validate()

    def test_json_response_size_and_shape_are_checked(self):
        for payload in (b"x" * 2_000_001, b"[]", b"invalid"):
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                read_json(io.BytesIO(payload))

    def test_plan_catalog_uses_selected_account_and_filters_hidden_models(self):
        rows = [{"slug": "one", "visibility": "list", "display_name": "First"}, {"slug": "secret", "visibility": "hide"},
                {"slug": "two", "visibility": "list"}]
        with patch("foreverairp.providers.request", return_value=response({"models": rows})) as http:
            plan = ChatGPTPlan(Mock(token=lambda: "account-token"))
            self.assertEqual(plan.models(), [("one", "First"), ("two", "two")])
            http.assert_called_once_with(ChatGPTPlan.URL + "/models", token="account-token")

    def test_plan_stream_returns_only_completed_text_and_sends_store_false(self):
        body = stream({"type": "response.output_text.delta", "delta": "Bon"},
                      {"type": "response.output_text.delta", "delta": "jour"}, {"type": "response.completed"})
        with patch("foreverairp.providers.request", return_value=body) as http:
            plan = ChatGPTPlan(Mock(token=lambda: "account-token"))
            self.assertEqual(plan.complete("account-model", "instr", "user"), "Bonjour")
        self.assertEqual(http.call_args.args[0], ChatGPTPlan.URL + "/responses")
        self.assertEqual(http.call_args.kwargs["token"], "account-token")
        self.assertEqual(json.loads(http.call_args.kwargs["data"]),
                         {"model": "account-model", "instructions": "instr", "input": "user", "store": False, "stream": True})

    def test_truncated_failed_and_empty_streams_discard_partial_answer(self):
        delta = {"type": "response.output_text.delta", "delta": "partial"}
        for body in (stream(delta), stream(delta, {"type": "response.failed"}), stream({"type": "response.completed"}),
                     io.BytesIO(b"data: invalid\n\n")):
            with self.subTest(body=body.getvalue()), self.assertRaises(ValueError):
                response_text(body)

    def test_sse_multiline_event_with_comments_and_keepalive(self):
        body = io.BytesIO(b': heartbeat\n\nevent: update\ndata: {"type":"response.output_text.delta",\ndata: "delta":"hi"}\n\n'
                          b'data: {"type":"response.completed"}\n\n')
        self.assertEqual(response_text(body), "hi")

    def test_completed_response_can_carry_text_without_delta_events(self):
        message = {"type": "message", "content": [{"type": "output_text", "text": "ready"}]}
        body = stream({"type": "response.completed", "response": {"output": [message]}})
        self.assertEqual(response_text(body), "ready")
