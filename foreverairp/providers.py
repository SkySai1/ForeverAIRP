"""HTTP transports for compatible servers and ChatGPT plan usage."""

import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request

from .i18n import tr
from .network import open_url


def request(url, *, token="", data=None, content_type="application/json", accept="application/json",
            timeout=45, revalidate=False):
    headers = {"Accept": accept}
    if revalidate:
        headers["Cache-Control"] = "no-cache"
    if data is not None:
        headers["Content-Type"] = content_type
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(url, headers=headers, data=data)
    try:
        return open_url(req, timeout=timeout, follow_redirects=False)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        hints = {401: tr("Check your key or sign in again."), 403: tr("Check model access."),
                 429: tr("The request or plan limit has been reached.")}
        hint = hints.get(code, tr("Check the server settings."))
        raise ValueError(tr("Server returned HTTP {0}. {1}", code, hint)) from None
    except (TimeoutError, URLError, OSError) as exc:
        raise ValueError(tr("Could not connect to the server. Check the address, connection and proxy settings.")) from exc


def read_json(response):
    try:
        data = response.read(2_000_001)
    except OSError as exc:
        raise ValueError(tr("Could not finish reading the server response. Check your connection.")) from exc
    if len(data) > 2_000_000:
        raise ValueError(tr("The server response exceeds the size limit."))
    try:
        result = json.loads(data)
    except ValueError as exc:
        raise ValueError(tr("Server returned invalid JSON.")) from exc
    if not isinstance(result, dict):
        raise ValueError(tr("Server returned invalid JSON."))
    return result


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


class CompatibleServer:
    def __init__(self, base_url, key=""):
        self.url = base_url.rstrip("/")
        self.key = key

    def models(self):
        with request(self.url + "/models", token=self.key) as response:
            data = read_json(response)
        if not isinstance(data.get("data"), list):
            raise ValueError(tr("Server did not return a model list."))
        return [(m["id"], m["id"]) for m in data["data"]
                if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"].strip()]

    def complete(self, model, instruction, text):
        messages = [{"role": "system", "content": instruction}, {"role": "user", "content": text}]
        with request(self.url + "/chat/completions", token=self.key,
                     data=json_bytes({"model": model, "messages": messages})) as response:
            data = read_json(response)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError(tr("Server did not return a model message.")) from None
        if not isinstance(content, str) or not content.strip():
            raise ValueError(tr("The model returned empty text."))
        return content


def response_text(lines):
    """Only publish a completed Responses stream, including multiline SSE data."""
    data_lines = []
    parts = []
    size = 0
    deadline = time.monotonic() + 90
    # Limit an individual read too, including a stream with no newline yet.
    chunks = iter(lambda: lines.readline(4_000_001), b"") if hasattr(lines, "readline") else lines
    for line in chunks:
        if time.monotonic() > deadline:
            raise ValueError(tr("ChatGPT response timed out."))
        size += len(line)
        if size > 4_000_000:
            raise ValueError(tr("The response stream is too large."))
        line = line.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))
        if line or not data_lines:
            continue
        payload = "\n".join(data_lines)
        data_lines.clear()
        if payload == "[DONE]":
            break
        try:
            event = json.loads(payload)
        except ValueError as exc:
            raise ValueError(tr("The ChatGPT response stream is damaged.")) from exc
        if not isinstance(event, dict):
            raise ValueError(tr("The ChatGPT response stream is damaged."))
        kind = event.get("type")
        if kind == "response.output_text.delta":
            if not isinstance(event.get("delta"), str):
                raise ValueError(tr("The ChatGPT stream contains no message text."))
            parts.append(event["delta"])
        elif kind == "response.completed":
            result = "".join(parts)
            if not result:
                output = event.get("response", {}).get("output", [])
                result = "".join(part["text"] for item in output if item.get("type") == "message"
                                 for part in item.get("content", [])
                                 if part.get("type") == "output_text" and isinstance(part.get("text"), str))
            if result.strip():
                return result
            break
        elif kind in {"error", "response.failed", "response.incomplete"}:
            raise ValueError(tr("ChatGPT stopped generating. Check the model and plan limits."))
    raise ValueError(tr("The ChatGPT response is incomplete or empty."))


class ChatGPTPlan:
    URL = "https://api.openai.com/v1"

    def __init__(self, session):
        self.session = session

    def models(self):
        with request(self.URL + "/models", token=self.session.token()) as response:
            data = read_json(response)
        if not isinstance(data.get("models"), list):
            raise ValueError(tr("ChatGPT did not return the account's model list."))
        return [(m["slug"], m.get("display_name") or m["slug"]) for m in data["models"]
                if isinstance(m, dict) and m.get("visibility") == "list"
                and isinstance(m.get("slug"), str) and m["slug"].strip()]

    def complete(self, model, instruction, text):
        payload = {"model": model, "instructions": instruction, "input": [{"role": "user", "content": text}],
                   "store": False, "stream": True}
        with request(self.URL + "/responses", token=self.session.token(), data=json_bytes(payload),
                     accept="text/event-stream") as response:
            try:
                return response_text(response)
            except (OSError, UnicodeDecodeError) as exc:
                raise ValueError(tr("Could not read the ChatGPT response. Try again.")) from exc
