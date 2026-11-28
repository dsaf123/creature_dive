"""Accounts for the hosted server, and the signed cookies that say who's playing.

An account is an internal id (it sets the save's seed, so it never changes)
linked to one or more sign-in identities, such as "github:1638422". Linking
by the provider's numeric id, not the user name, means a renamed GitHub
account keeps its saves, and Google or Apple can be linked to the same
account later.

The store is one JSON file. It keeps only what's needed to show who you are:
the provider, its id, the user name and display name. No email, no tokens.
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

COOKIE_DAYS = 365


def new_account_id() -> str:
    return "a-" + secrets.token_hex(6)


def load_secret(path: Path, env: str = "SESSION_SECRET") -> bytes:
    """The key that signs cookies: from the environment, or a file made once
    on the server's disk, so restarts and deploys keep everyone signed in."""
    if os.environ.get(env):
        return os.environ[env].encode()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    return path.read_text().strip().encode()


def sign(secret: bytes, value: str, purpose: str = "session") -> str:
    mac = hmac.new(secret, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()
    return f"{value}.{mac}"


def unsign(secret: bytes, signed: str, purpose: str = "session") -> str | None:
    value, _, mac = signed.rpartition(".")
    if not value:
        return None
    good = hmac.new(secret, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()
    return value if hmac.compare_digest(mac.encode(), good.encode()) else None


class AccountStore:
    def __init__(self, path: Path, claims: dict[str, str] | None = None, clock=time.time):
        """claims: identity -> account id, for accounts made before sign-in
        existed (the owner's "player" save claimed by their GitHub id)."""
        self.path = path
        self.claims = claims or {}
        self.clock = clock
        self.lock = threading.Lock()
        self.data = json.loads(path.read_text()) if path.exists() else {"accounts": {}, "links": {}}

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, self.path)

    def get(self, account_id: str) -> dict | None:
        with self.lock:
            return self.data["accounts"].get(account_id)

    def ids(self) -> list[str]:
        with self.lock:
            return sorted(self.data["accounts"])

    def count(self) -> int:
        with self.lock:
            return len(self.data["accounts"])

    def remove(self, account_id: str) -> None:
        """Forget an account and every sign-in linked to it (its owner deleted it)."""
        with self.lock:
            if self.data["accounts"].pop(account_id, None) is None:
                raise ValueError("no such account")
            self.data["links"] = {who: a for who, a in self.data["links"].items() if a != account_id}
            self._write()

    def link(self, account_id: str, provider: str, provider_id: str, login: str, name: str | None) -> dict:
        """Add another sign-in to an existing account, so either one opens it.
        A sign-in that already opens another account is refused (ValueError):
        accounts aren't merged."""
        identity = f"{provider}:{provider_id}"
        with self.lock:
            acct = self.data["accounts"].get(account_id)
            if acct is None:
                raise ValueError("no such account")
            holder = self.data["links"].get(identity) or self.claims.get(identity)
            if holder is not None and holder != account_id:
                raise ValueError("that sign-in already has its own account")
            acct["identities"][identity] = {"provider": provider, "login": login, "name": name or login}
            self.data["links"][identity] = account_id
            self._write()
            return json.loads(json.dumps(acct))

    def sign_in(self, provider: str, provider_id: str, login: str, name: str | None) -> dict:
        """The account for this identity, made on first sign-in."""
        identity = f"{provider}:{provider_id}"
        with self.lock:
            account_id = self.data["links"].get(identity) or self.claims.get(identity) or new_account_id()
            acct = self.data["accounts"].get(account_id)
            if acct is None:
                acct = {"id": account_id, "created": int(self.clock()), "identities": {}}
                self.data["accounts"][account_id] = acct
            acct["identities"][identity] = {"provider": provider, "login": login, "name": name or login}
            acct["last_sign_in"] = int(self.clock())
            self.data["links"][identity] = account_id
            self._write()
            return json.loads(json.dumps(acct))
