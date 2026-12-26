"""Who a reader is, as far as the front desk knows: the cookie secret, the network-range
digest, the reader cookie and the form token."""

import hashlib
import hmac
import ipaddress
import logging
import os
import re
import secrets
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from itsdangerous import BadData, URLSafeSerializer

from aiportal.db import from_db, to_db
from aiportal.settings import SettingsError, read_gateway_key

_READER_ID = re.compile(r"[0-9a-f]{32}")
_LOG = logging.getLogger("aiportal.frontdesk")


def load_or_create_secret(path: Path) -> str:
    # Raised after the `try`, as in `read_gateway_key`: the new error keeps no context.
    failure = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # a new folder is private, as the secret is
        _create_secret_if_none(path)
    except OSError as error:
        failure = f"cannot create cookie secret file {path}: {error.strerror}"
    if failure is not None:
        raise SettingsError(failure)
    return read_gateway_key(path, kind="cookie secret file")


def _create_secret_if_none(path: Path) -> None:
    """Writes a new secret where the file is missing, empty or blank.

    The secret is written whole under another name and only then given its own, so that a crash
    cannot leave part of a file there."""
    try:
        blank = not path.read_bytes().decode("utf-8", errors="replace").strip()
    except FileNotFoundError:
        missing = True
    except OSError:
        return  # the reading that follows says what is wrong
    else:
        if not blank:
            return
        missing = False
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # mode 600
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(secrets.token_urlsafe(48))
            file.flush()
            os.fsync(file.fileno())  # on disk before it has the name, should the power fail
        if missing:
            try:
                os.link(temporary, path)  # unlike a rename, fails when another process was first
            except FileExistsError:
                return
        else:
            os.replace(temporary, path)  # a blank file holds nothing to protect
    finally:
        Path(temporary).unlink(missing_ok=True)
    _LOG.warning("created a new cookie secret at %s", path)


def new_reader_id() -> str:
    return secrets.token_hex(16)


def range_digest(address: str, salt: str, v4_bits: int) -> str | None:
    """The salted digest of the address's IPv4 network; None without an IPv4 address."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address):
        parsed = parsed.ipv4_mapped
        if parsed is None:
            return None
    network = ipaddress.ip_network((parsed, v4_bits), strict=False).network_address
    return hashlib.sha256(f"{salt}:{network}".encode()).hexdigest()


@dataclass(frozen=True)
class FormToken:
    matchup_id: int
    order: tuple[int, ...]
    digest: str
    reader: str  # the reader id this form will use when the browser has no cookie yet


class Signer:
    def __init__(self, secret: str) -> None:
        self._key = secret.encode()
        # Two salts, so that neither kind of text is accepted as the other.
        self._readers = URLSafeSerializer(secret, salt="reader")
        self._forms = URLSafeSerializer(secret, salt="form")

    def reader_cookie(self, reader_id: str) -> str:
        return self._readers.dumps(reader_id)

    def read_reader(self, cookie: str | None) -> str | None:
        if cookie is None:
            return None
        try:
            reader_id = self._readers.loads(cookie)
        except (BadData, UnicodeError):  # UnicodeError: a lone surrogate cannot be encoded
            return None
        if not isinstance(reader_id, str) or not _READER_ID.fullmatch(reader_id):
            return None
        return reader_id

    def _tag(self, matchup_id: int, reader: str, issued_text: str, entry_id: int) -> str:
        message = f"order:{matchup_id}:{reader}:{issued_text}:{entry_id}".encode()
        return hmac.new(self._key, message, "sha256").hexdigest()[:16]

    def form_token(self, token: FormToken, now: datetime) -> str:
        # A token is signed, not encrypted, and entry ids follow the order the answers were saved in:
        # the columns are named by tags that only the holder of the secret can trace to an id.
        issued_text = to_db(now)
        tags = [self._tag(token.matchup_id, token.reader, issued_text, entry) for entry in token.order]
        return self._forms.dumps(
            {"m": token.matchup_id, "o": tags, "d": token.digest, "r": token.reader, "t": issued_text}
        )

    def read_form_token(self, text: str | None, now: datetime, max_age: timedelta,
                        entries: Sequence[int]) -> FormToken | None:
        """`entries`: the ids of the matchup being served; the token must order exactly these."""
        if text is None:
            return None
        try:
            payload = self._forms.loads(text)
        except (BadData, UnicodeError):
            return None
        if not isinstance(payload, dict) or payload.keys() != {"m", "o", "d", "r", "t"}:
            return None
        matchup_id, order, digest, reader, issued_text = (payload[key] for key in ("m", "o", "d", "r", "t"))
        if (
            type(matchup_id) is not int
            or type(order) is not list
            or not all(type(value) is str for value in (*order, digest, reader, issued_text))
        ):
            return None
        try:
            issued = from_db(issued_text)
        except ValueError:
            return None
        if not timedelta(0) <= now - issued <= max_age:
            return None
        ids = {self._tag(matchup_id, reader, issued_text, entry): entry for entry in entries}
        if len(order) != len(ids) or set(order) != ids.keys():
            return None
        return FormToken(matchup_id, tuple(ids[tag] for tag in order), digest, reader)
