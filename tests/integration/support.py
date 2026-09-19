"""Sanitized helpers for the supported-path journey test.

Extracted from the disposable founder walkthrough harness. Nothing disposable survived the move: there
is no credential, TOTP seed, recovery code, session cookie, invitation or challenge token, host, schema
or preview domain in this module. Identities are fictitious, passwords and TOTP seeds are generated at
run time, and the one-time tokens are read only from the captured mail backend the test settings
already provide (``django.core.mail.backends.locmem``). The seeds never leave the process and are never
written to disk.

The TOTP helpers reuse the production ``platform_core.identity.authentication`` primitives rather than
reimplementing RFC 6238, so a change to the kernel's drift or replay policy is exercised here too.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from typing import Any

from django.core import mail  # type: ignore[import-untyped]
from django.test import Client  # type: ignore[import-untyped]

from platform_core.identity import authentication as auth

WINDOW_SECONDS = 30


def make_password() -> str:
    """A fresh fictitious passphrase that satisfies the operator password policy."""
    return f"Corr3ct-Horse-{secrets.token_hex(6)}!"


def totp_sequence(secret: str, count: int = 3) -> list[str]:
    """``count`` strictly ascending current codes for a factor, in consumption order.

    The kernel refuses a code whose time step is not strictly newer than the last accepted one, so a
    sequence must ascend. The first step sits one window behind the clock and the last one window
    ahead, which keeps every code inside the repository's +/-1 drift while the assertions run in
    seconds. If the window is about to turn (fewer than six seconds left), the helper waits, so the
    lowest step cannot fall out of drift between generation and the first verification.
    """
    while True:
        now = time.time()
        remaining = WINDOW_SECONDS - (now % WINDOW_SECONDS)
        if remaining < 6:
            time.sleep(remaining + 0.5)
            continue
        base = int(now // WINDOW_SECONDS)
        first = base - ((count - 1) // 2)
        return [
            auth.totp_code(secret, timestamp=(first + offset) * WINDOW_SECONDS)
            for offset in range(count)
        ]


def post(
    client: Client,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    server_name: str = "testserver",
) -> Any:
    data = json.dumps(body) if body is not None else None
    return client.post(path, data=data, content_type="application/json", SERVER_NAME=server_name)


def get(client: Client, path: str, *, server_name: str = "testserver") -> Any:
    return client.get(path, SERVER_NAME=server_name)


def first_match(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text)
    return match.group(1) if match else None


def last_mail_body() -> str:
    """The body of the most recently submitted security email, held by the locmem backend."""
    return str(mail.outbox[-1].body)


def first_id(payload: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = payload.get(key)
        if value:
            return str(value)
    raise AssertionError(f"no identifier in response keys {sorted(payload)}")
