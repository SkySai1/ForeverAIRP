import base64
import hashlib
import io
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, build_opener
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from foreverairp.plan import ISSUER, NEW_CLIENT, SCOPE, PlanSession, authorization_code, verify_identity


class IdentityVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key(), as_dict=True)
        cls.jwk = {**public, "alg": "RS256", "kid": "current", "use": "sig"}

    def setUp(self):
        self.now = int(time.time())
        self.http = self.enterContext(patch("foreverairp.plan.request"))
        self.http.side_effect = lambda *a, **kw: self.key_set([self.jwk])
        self.claims = dict(iss=ISSUER, sub="test-subject", aud="issued-client", iat=self.now,
                           exp=self.now + 3600, nonce="attempt-nonce")

    @staticmethod
    def key_set(keys):
        return io.BytesIO(json.dumps({"keys": keys}).encode())

    def token(self, *, key=None, **claims):
        return jwt.encode({**self.claims, **claims}, key or self.key, algorithm="RS256", headers={"kid": "current"})

    def verify(self, token):
        with patch("jwt.api_jwt.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromtimestamp(self.now, timezone.utc)
            return verify_identity(token, "issued-client", "attempt-nonce")

    def test_new_id_token_survives_small_difference_between_issuer_and_windows_time(self):
        for seconds_ahead in (3, 8, 30):
            with self.subTest(seconds_ahead=seconds_ahead):
                token = self.token(iat=self.now + seconds_ahead, nbf=self.now + seconds_ahead)
                self.assertEqual(self.verify(token)["sub"], "test-subject")

    def test_clock_outside_tolerance_and_expired_identity_remain_rejected(self):
        for claim in ({"iat": self.now + 31}, {"nbf": self.now + 31}, {"exp": self.now - 31}):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, "clock"):
                self.verify(self.token(**claim))

    def test_key_rotation_gets_the_current_key_before_verifying_signature(self):
        self.http.side_effect = [self.key_set([{**self.jwk, "kid": "previous"}]), self.key_set([self.jwk])]
        self.assertEqual(self.verify(self.token())["aud"], "issued-client")
        self.assertEqual(self.http.call_count, 2)

    def test_empty_key_set_during_rollover_is_retried(self):
        self.http.side_effect = [self.key_set([]), self.key_set([self.jwk])]
        self.assertEqual(self.verify(self.token())["sub"], "test-subject")
        self.assertEqual(self.http.call_count, 2)

    def test_persistent_key_unavailability_is_distinct_from_an_invalid_signature(self):
        self.http.side_effect = lambda *a, **kw: self.key_set([])
        with self.assertRaisesRegex(ValueError, "signing key"):
            self.verify(self.token())
        self.assertLessEqual(self.http.call_count, 2)

    def test_temporary_key_download_failure_retries_without_exchanging_the_code_again(self):
        self.http.side_effect = [ValueError("HTTP 503"), self.key_set([self.jwk])]
        self.assertEqual(self.verify(self.token())["nonce"], "attempt-nonce")
        self.assertEqual(self.http.call_count, 2)

    def test_wrong_signature_is_rejected_without_retrying_or_disclosing_token(self):
        wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        token = self.token(key=wrong_key)
        with self.assertRaisesRegex(ValueError, "signature") as error:
            self.verify(token)
        self.assertNotIn(token, str(error.exception))
        self.assertNotIn("test-subject", str(error.exception))
        self.http.assert_called_once()

    def test_issuer_audience_and_nonce_failures_identify_the_failed_check(self):
        for changes, text in (({"iss": "https://other.invalid"}, "issuer"), ({"aud": "other-client"}, "client"),
                              ({"nonce": "different"}, "session")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, text):
                self.verify(self.token(**changes))
        del self.claims["nonce"]
        with self.assertRaisesRegex(ValueError, "nonce"):
            self.verify(self.token())

    def test_multi_audience_identity_requires_the_registered_authorized_party(self):
        audiences = ["issued-client", "other-client"]
        self.assertEqual(self.verify(self.token(aud=audiences, azp="issued-client"))["sub"], "test-subject")
        for changes in ({"aud": audiences}, {"aud": audiences, "azp": "other-client"}, {"azp": "other-client"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "client"):
                self.verify(self.token(**changes))

    def test_bad_identity_during_reauthorization_keeps_the_working_profile(self):
        tokens = dict(scope=SCOPE, access_token="working", refresh_token="refresh",
                      expires_in=3600, id_token=self.token())
        with tempfile.TemporaryDirectory() as temp:
            saved = {}
            self.enterContext(patch("foreverairp.plan.read_secret", side_effect=lambda path: saved.get(path, b"")))
            self.enterContext(patch("foreverairp.plan.write_secret", side_effect=saved.__setitem__))
            self.enterContext(patch("foreverairp.plan.authorization_code",
                                    return_value=({"client_id": "issued-client"}, "attempt-nonce")))
            exchange = self.enterContext(patch("foreverairp.plan.exchange", return_value=tokens))
            session = PlanSession(Path(temp))
            session.sign_in()
            stored = saved.copy()
            exchange.return_value = {**tokens, "access_token": "unverified", "id_token": self.token(aud="other")}
            with self.assertRaisesRegex(ValueError, "different client"):
                session.sign_in()
            self.assertEqual(saved, stored)
            self.assertEqual(PlanSession(Path(temp)).token(), "working")


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.enterContext(patch("foreverairp.plan.read_secret", side_effect=lambda p: p.read_bytes() if p.exists() else b""))
        self.enterContext(patch("foreverairp.plan.write_secret", side_effect=lambda p, data: p.write_bytes(data)))
        self.session = PlanSession(self.directory)
        self.tokens = dict(scope=SCOPE, access_token="access", refresh_token="refresh", expires_in=3600, id_token="id")
        self.code = self.enterContext(patch("foreverairp.plan.authorization_code", return_value=({"client_id": "issued"}, "nonce")))
        self.exchange = self.enterContext(patch("foreverairp.plan.exchange", return_value=self.tokens))
        self.identity = self.enterContext(patch("foreverairp.plan.verify_identity", return_value={"sub": "one", "email": "one@example.org"}))

    def test_first_sign_in_persists_identity_and_restores_token_without_network(self):
        self.assertEqual(self.session.sign_in(), "one@example.org")
        resumed = PlanSession(self.directory)
        self.assertEqual(resumed.token(), "access")
        self.assertEqual(resumed.saved["client_id"], "issued")
        self.identity.assert_called_once_with("id", "issued", "nonce")
        self.exchange.assert_called_once()

    def test_reauthorization_reuses_host_registration_and_rejects_another_subject(self):
        self.session.sign_in()
        host, previous = self.code.call_args.args
        self.assertEqual(previous, {})
        self.identity.return_value = {"sub": "other"}
        with self.assertRaisesRegex(ValueError, "different account"):
            self.session.sign_in()
        self.assertEqual(self.code.call_args.args[0], host)
        self.assertEqual(self.code.call_args.args[1]["client_id"], "issued")
        self.assertEqual(self.session.saved["subject"], "one")

    def test_explicit_account_switch_uses_fresh_registration(self):
        self.session.sign_in()
        self.code.return_value = ({"client_id": "two-issued"}, "nonce")
        self.identity.return_value = {"sub": "two"}
        self.exchange.return_value = {**self.tokens, "access_token": "second-access"}
        self.assertEqual(self.session.sign_in(new=True), "two")
        self.assertEqual(self.code.call_args.args[1], {})
        self.assertEqual(PlanSession(self.directory).token(), "second-access")
        self.session.select("issued")
        self.assertEqual(PlanSession(self.directory).token(), "access")
        self.assertEqual(len(self.session.accounts()), 2)

    def test_declined_plan_consent_retains_identity_and_blocks_inference(self):
        self.exchange.return_value = {"id_token": "id", "scope": "openid profile"}
        self.session.sign_in()
        with self.assertRaisesRegex(ValueError, "allow use"):
            self.session.token()
        self.assertEqual(PlanSession(self.directory).saved["subject"], "one")

    def test_loads_previous_single_account_file_and_preserves_it_after_adding_an_account(self):
        self.session.sign_in()
        self.session.path.write_bytes(json.dumps(self.session.saved).encode())
        migrated = PlanSession(self.directory)
        self.assertEqual(migrated.token(), "access")
        self.code.return_value = ({"client_id": "second-id"}, "other-nonce")
        migrated.sign_in(new=True)
        restored = PlanSession(self.directory)
        self.assertEqual(restored.active, "second-id")
        self.assertEqual({client for client, _ in restored.accounts()}, {"issued", "second-id"})
        self.assertEqual(len({label for _, label in restored.accounts()}), 2)

    def test_existing_registration_cannot_be_rebound_to_another_subject(self):
        self.session.sign_in()
        self.identity.return_value = {"sub": "other"}
        with self.assertRaisesRegex(ValueError, "another account"):
            self.session.sign_in(new=True)
        self.assertEqual(PlanSession(self.directory).saved["subject"], "one")

    def test_failed_registration_save_leaves_active_account_usable(self):
        self.session.sign_in()
        self.code.return_value = ({"client_id": "another-id"}, "nonce")
        with patch("foreverairp.plan.write_secret", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.session.sign_in(new=True)
        self.assertEqual((self.session.active, self.session.token()), ("issued", "access"))
        with self.assertRaises(ValueError):
            self.session.select("another-id")
        self.assertEqual(PlanSession(self.directory).active, "issued")

    def test_refresh_rotates_credentials_once_and_retains_grant(self):
        self.tokens["expires_in"] = 0
        self.session.sign_in()
        self.exchange.return_value = dict(access_token="renewed", refresh_token="rotated", expires_in=3600)
        self.assertEqual(self.session.token(), "renewed")
        self.assertEqual(self.session.token(), "renewed")
        self.assertEqual(self.exchange.call_count, 2)
        self.exchange.assert_called_with(dict(grant_type="refresh_token", client_id="issued", refresh_token="refresh"))
        self.assertEqual(PlanSession(self.directory).saved["refresh_token"], "rotated")

    def test_failed_refresh_leaves_previous_credentials_for_retry(self):
        self.tokens["expires_in"] = 0
        self.session.sign_in()
        self.exchange.side_effect = ValueError("unavailable")
        with self.assertRaises(ValueError):
            self.session.token()
        self.assertEqual(PlanSession(self.directory).saved["refresh_token"], "refresh")

    def test_fresh_session_requires_login(self):
        with self.assertRaisesRegex(ValueError, "Sign in"):
            self.session.token()
        self.exchange.assert_not_called()

    def test_callback_binds_state_redirect_pkce_and_issued_client(self):
        params = {}
        failures = []
        cancel = threading.Event()
        workers = []

        def browser(url):
            params.update(parse_qs(urlsplit(url).query))

            def callback():
                try:
                    client = build_opener(ProxyHandler({}))
                    endpoint = params["redirect_uri"][0]
                    with self.assertRaises(HTTPError) as error:
                        client.open(endpoint + "?code=wrong&state=wrong", timeout=2)
                    self.assertEqual(error.exception.code, 400)
                    error.exception.close()
                    query = urlencode(dict(code="returned", state=params["state"][0], client_id="registered"))
                    with client.open(endpoint + "?" + query, timeout=2) as reply:
                        self.assertEqual(reply.status, 200)
                except Exception as exc:
                    failures.append(exc)
                    cancel.set()

            thread = threading.Thread(target=callback)
            workers.append(thread)
            thread.start()
            return True

        fields, nonce = authorization_code("urn:uuid:example", {}, open_browser=browser, cancelled=cancel)
        workers[0].join(3)
        self.assertFalse(failures)
        self.assertEqual(params["client_id"], [NEW_CLIENT])
        self.assertEqual(params["nonce"], [nonce])
        self.assertEqual(fields["client_id"], "registered")
        self.assertEqual(fields["redirect_uri"], params["redirect_uri"][0])
        digest = hashlib.sha256(fields["code_verifier"].encode()).digest()
        self.assertEqual(params["code_challenge"], [base64.urlsafe_b64encode(digest).decode().rstrip("=")])

    def test_id_token_validates_signature_nonce_and_audience(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = int(time.time())
        claims = dict(iss=ISSUER, sub="subject", aud="client", iat=now, exp=now + 120, nonce="bound")
        token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})
        public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        payload = json.dumps({"keys": [{**public, "kid": "test-key", "use": "sig"}]}).encode()
        with patch("foreverairp.plan.request", side_effect=lambda *a, **kw: io.BytesIO(payload)) as http:
            self.assertEqual(verify_identity(token, "client", "bound")["sub"], "subject")
            http.assert_called_once_with(ISSUER + "/.well-known/jwks.json", timeout=10, revalidate=True)
            for audience, nonce in [("different", "bound"), ("client", "other")]:
                with self.subTest(audience=audience, nonce=nonce), self.assertRaises(ValueError):
                    verify_identity(token, audience, nonce)
