"""HTTPS requests that return JSON, with a certificate store that works on a
fresh macOS Python as well as in the Docker image."""

import json
import os
import ssl
import urllib.request

USER_AGENT = "creature-dive-ledger"
_context = None


def context() -> ssl.SSLContext:
    global _context
    if _context is None:
        ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        if not ctx.get_ca_certs() and os.path.exists("/etc/ssl/cert.pem"):
            ctx.load_verify_locations("/etc/ssl/cert.pem")  # python.org builds on macOS ship without one
        _context = ctx
    return _context


def get_json(url: str, timeout: float = 15) -> object:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=context()) as r:
        return json.load(r)


def post_json(url: str, body: object, timeout: float = 15) -> object:
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data, {"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=context()) as r:
        return json.load(r)
