"""HTTP routing shared by the assistant's providers, sign-in and downloads."""

import os
import sys
from ipaddress import ip_address
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (HTTPRedirectHandler, ProxyHandler, build_opener, getproxies,
                            getproxies_environment, proxy_bypass_environment)

from .i18n import tr

def _is_loopback(host):
    host = host.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class _SystemProxy(ProxyHandler):
    def __init__(self):
        super().__init__({})  # Select a route for each URL, including redirects.
        self.use_environment = os.environ.get("FOREVERAIRP_PROXY_MODE", "system").casefold() == "environment"

    def http_open(self, req):
        if req.has_proxy() or _is_loopback(urlsplit(req.full_url).hostname or ""):
            return None
        if sys.platform == "win32":
            proxies = getproxies_environment() if self.use_environment else {}
            if proxies and proxy_bypass_environment(req.host, proxies):
                return None
            if req.type not in proxies:
                from .winhttp import open_request
                return open_request(req)
        else:
            proxies = getproxies()
        if req.type in proxies:
            return self.proxy_open(req, proxies[req.type], req.type)
        return None

    https_open = http_open


class _Redirects(HTTPRedirectHandler):
    def __init__(self, follow):
        self.follow = follow

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.follow or urlsplit(newurl).scheme not in {"http", "https"}:
            return None
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Proxy-authorization")
        return redirected


def open_url(url, *, timeout, follow_redirects=True):
    opener = build_opener(_SystemProxy(), _Redirects(follow_redirects))
    try:
        return opener.open(url, timeout=timeout)
    except HTTPError as exc:
        if exc.code != 407:
            raise
        exc.close()
    except URLError as exc:
        # urllib reports a rejected HTTPS CONNECT tunnel as a connection error.
        if not str(exc.reason).startswith("Tunnel connection failed: 407 "):
            raise
    raise ValueError(tr("The proxy requires authentication (HTTP 407). Check proxy settings."))
