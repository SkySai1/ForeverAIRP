"""Public Sign in with ChatGPT flow for locally installed applications."""

import base64
import hashlib
import json
import secrets
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt

from .i18n import tr
from .providers import ChatGPTPlan, read_json, request
from .settings import write_atomic
from .windows import read_secret, write_secret

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN_URL = ISSUER + "/api/accounts/oauth/token"
SCOPE = "chatgpt.tokens.use.direct"
NEW_CLIENT = "dynamic_agent_client"
ID_TOKEN_CLOCK_TOLERANCE = 30  # Seconds of skew between Windows and the OpenAI issuer.


def exchange(fields):
    with request(TOKEN_URL, data=urlencode({**fields, "resource": ChatGPTPlan.URL}).encode("ascii"),
                 content_type="application/x-www-form-urlencoded") as response:
        return read_json(response)


def _signing_key(kid):
    # A new key may appear between token issuance and publication of the public set.
    for attempt in range(2):
        try:
            with request(ISSUER + "/.well-known/jwks.json", timeout=10, revalidate=True) as response:
                data = read_json(response)
        except ValueError as exc:
            if attempt == 1:
                raise ValueError(tr("Could not load the OpenAI signing keys. {0}", exc)) from exc
            continue
        try:
            keys = jwt.PyJWKSet.from_dict(data).keys
        except jwt.PyJWKSetError:
            continue
        for key in keys:
            if key.key_id == kid and key.public_key_use in (None, "sig") and key.algorithm_name == "RS256":
                return key.key
    raise ValueError(tr("OpenAI has not published a matching signing key. Try signing in again shortly."))


def verify_identity(token, client_id, nonce):
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
            raise ValueError(tr("Invalid OpenAI signature parameters."))
        claims = jwt.decode(token, _signing_key(header["kid"]), algorithms=["RS256"],
                            audience=client_id, issuer=ISSUER, leeway=ID_TOKEN_CLOCK_TOLERANCE,
                            options={"require": ["iss", "aud", "exp", "iat", "sub", "nonce"]})
    except (jwt.ImmatureSignatureError, jwt.ExpiredSignatureError) as exc:
        raise ValueError(tr("The OpenAI ID token is outside its validity period. Check the Windows clock and sign in again.")) from exc
    except jwt.MissingRequiredClaimError as exc:
        raise ValueError(tr("The OpenAI ID token is missing the required field {0}. Sign in again.", exc.claim)) from exc
    except jwt.InvalidIssuerError as exc:
        raise ValueError(tr("The ID token issuer does not match OpenAI. Sign in again.")) from exc
    except jwt.InvalidAudienceError as exc:
        raise ValueError(tr("The OpenAI ID token was issued for a different client. Sign in again.")) from exc
    except jwt.InvalidSignatureError as exc:
        raise ValueError(tr("The OpenAI ID token signature is invalid. Sign in again.")) from exc
    except jwt.PyJWTError as exc:
        raise ValueError(tr("Could not verify the OpenAI account identity. Sign in again.")) from exc
    signed_nonce = claims["nonce"]
    if not isinstance(signed_nonce, str) or not secrets.compare_digest(signed_nonce.encode(), nonce.encode()):
        raise ValueError(tr("Could not verify the OpenAI session."))
    audiences = claims["aud"]
    needs_authorized_party = "azp" in claims or (isinstance(audiences, list) and len(audiences) > 1)
    if needs_authorized_party and claims.get("azp") != client_id:
        raise ValueError(tr("The OpenAI ID token was issued for a different client. Sign in again."))
    if not isinstance(claims["sub"], str) or not claims["sub"].strip():
        raise ValueError(tr("OpenAI did not return an account ID."))
    return claims


def authorization_code(host_id, previous, *, open_browser=webbrowser.open, cancelled=None):
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The request URL contains a single-use authorization code.

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query, keep_blank_values=True)
            if url.path != "/auth/callback" or query.get("state") != [state]:
                self.send_error(400)
                return
            result.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(tr("Return to ForeverAIRP.").encode("utf-8"))

    class Loopback(HTTPServer):
        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(2)
            return connection, address

    with Loopback(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/auth/callback"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = dict(client_id=previous.get("client_id", NEW_CLIENT), ext_agent_host_id=host_id,
                      response_type="code", redirect_uri=redirect, resource=ChatGPTPlan.URL,
                      scope="openid profile email offline_access resource.invoke " + SCOPE,
                      state=state, nonce=nonce, code_challenge_method="S256", code_challenge=challenge)
        if previous.get("client_id"):
            if previous.get("id_token"):
                params["id_token_hint"] = previous["id_token"]
            if SCOPE not in previous.get("scope", "").split():
                params["prompt"] = "consent"
        else:
            params["agent_name_hint"] = "ForeverAIRP"
        if not open_browser(AUTHORIZE + "?" + urlencode(params)):
            raise ValueError(tr("Could not open the browser for ChatGPT sign-in."))
        deadline = time.monotonic() + 180
        server.timeout = 0.3
        while not result and time.monotonic() < deadline and not (cancelled and cancelled.is_set()):
            server.handle_request()
    if "error" in result or len(result.get("code", [])) != 1 or not result["code"][0]:
        raise ValueError(tr("ChatGPT sign-in was cancelled or timed out."))
    clients = result.get("client_id", [previous.get("client_id")])
    client = clients[0] if len(clients) == 1 else None
    if not client or client == NEW_CLIENT or (previous and previous["client_id"] != client):
        raise ValueError(tr("OpenAI returned an invalid registration ID."))
    fields = dict(grant_type="authorization_code", client_id=client, code=result["code"][0],
                  redirect_uri=redirect, code_verifier=verifier)
    return fields, nonce


class PlanSession:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / "chatgpt.bin"
        self.lock = threading.RLock()
        self.active = ""
        self.profiles = {}
        stored = read_secret(self.path)
        if stored:
            data = json.loads(stored)
            if "client_id" in data:  # Existing installations stored just the active registration.
                self.active = data["client_id"]
                self.profiles = {self.active: data}
            else:
                self.active = data["active"]
                self.profiles = data["profiles"]

    @property
    def saved(self):
        return self.profiles.get(self.active, {})

    def accounts(self):
        with self.lock:
            return [(client, f"{row['label']} ({client})") for client, row in self.profiles.items()]

    def _store(self, profiles, active):
        write_secret(self.path, json.dumps({"profiles": profiles, "active": active}).encode())
        self.profiles = profiles
        self.active = active

    def select(self, client):
        with self.lock:
            if client not in self.profiles:
                raise ValueError(tr("Select a saved ChatGPT account."))
            if self.active != client:
                self._store(self.profiles, client)

    def _save(self, record):
        client = record["client_id"]
        if client in self.profiles and self.profiles[client]["subject"] != record["subject"]:
            raise ValueError(tr("This ChatGPT registration belongs to another account."))
        self._store({**self.profiles, client: record}, client)

    def _host(self):
        path = self.directory / "host-id"
        if not path.exists():
            write_atomic(path, uuid.uuid4().urn.encode("ascii"))
        return path.read_text(encoding="ascii")

    def sign_in(self, *, new=False, cancelled=None):
        with self.lock:
            previous = {} if new else self.saved.copy()
        fields, nonce = authorization_code(self._host(), previous, cancelled=cancelled)
        tokens = exchange(fields)
        if not isinstance(tokens.get("id_token"), str):
            raise ValueError(tr("OpenAI did not return account credentials."))
        identity = verify_identity(tokens["id_token"], fields["client_id"], nonce)
        if previous and identity["sub"] != previous["subject"]:
            raise ValueError(tr("A different account was selected. Use Add account."))
        record = dict(client_id=fields["client_id"], subject=identity["sub"],
                      label=identity.get("email") or identity["sub"], id_token=tokens["id_token"])
        with self.lock:
            self._update_tokens(record, tokens)
        return record["label"]

    def _update_tokens(self, record, tokens):
        scope = tokens.get("scope", record.get("scope", ""))
        if not isinstance(scope, str):
            raise ValueError(tr("OpenAI returned incomplete session data."))
        expiry = tokens.get("expires_in", 0)
        if SCOPE in scope.split() and (not isinstance(tokens.get("access_token"), str)
                                       or not tokens["access_token"] or "expires_in" not in tokens):
            raise ValueError(tr("OpenAI returned incomplete session data."))
        try:
            expires = time.time() + int(expiry)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(tr("OpenAI returned an invalid session lifetime.")) from exc
        self._save({**record, "scope": scope, "access_token": tokens.get("access_token", ""),
                    "refresh_token": tokens.get("refresh_token") or record.get("refresh_token", ""),
                    "expires": expires})

    def token(self):
        with self.lock:
            if not self.saved:
                raise ValueError(tr("Sign in to ChatGPT on the Connection tab first."))
            if SCOPE not in self.saved["scope"].split():
                raise ValueError(tr("Sign in again and allow use of your ChatGPT plan."))
            if self.saved["expires"] < time.time() + 60:
                if not self.saved["refresh_token"]:
                    raise ValueError(tr("Sign in to ChatGPT again to renew your session."))
                tokens = exchange(dict(grant_type="refresh_token", client_id=self.saved["client_id"],
                                       refresh_token=self.saved["refresh_token"]))
                self._update_tokens(self.saved, tokens)
                if SCOPE not in self.saved["scope"].split():
                    raise ValueError(tr("Sign in again and allow use of your ChatGPT plan."))
            return self.saved["access_token"]
