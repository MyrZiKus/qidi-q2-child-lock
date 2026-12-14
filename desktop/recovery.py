"""Portable, versioned settings copy. Only the desktop handles the passphrase."""

import json
import os
from pathlib import Path

import diagnostics

PREFIX = "Q2-PREFERENCES "
MAGIC = b"Q2LOCK\x01"
ENVIRONMENT = ("firmware", "kernel", "python", "arch", "touch", "display")
FIELDS = {"timeout", "stop", "auto", *ENVIRONMENT}


def validate(data):
    if (
        not isinstance(data, dict)
        or data.keys() not in (FIELDS, FIELDS | {"language"})
        or data.get("language", "ru") not in ("ru", "en")
        or type(data["timeout"]) is not int
        or not 1 <= data["timeout"] <= 86400
        or type(data["stop"]) is not bool
        or type(data["auto"]) is not bool
        or not diagnostics.firmware_version(data["firmware"])
        or any(
            not diagnostics.allowed(k, data[k]) or data[k] == "unknown"
            for k in ENVIRONMENT
            if k != "firmware"
        )
        or data["arch"] != "aarch64"
        or data["touch"] != "found"
        or data["display"] != "found"
    ):
        raise ValueError("Invalid recovery settings")
    return data


def parse(log):
    lines = [line[len(PREFIX) :] for line in log.splitlines() if line.startswith(PREFIX)]
    if len(lines) != 1 or len(lines[0]) > 1024:
        raise ValueError("Invalid recovery response")
    return validate(json.loads(lines[0]))


def cipher(password, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    if len(password.strip()) < 12:
        raise ValueError("Backup passphrase required")
    key = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode("utf-8"))
    return AESGCM(key)


def load(path, password):
    from cryptography.exceptions import InvalidTag

    with Path(path).open("rb") as f:
        blob = f.read(4097)
    if not blob.startswith(MAGIC) or not len(MAGIC) + 44 < len(blob) <= 4096:
        raise ValueError("Invalid recovery file")
    body = blob[len(MAGIC) :]
    try:
        raw = cipher(password, body[:16]).decrypt(body[16:28], body[28:], MAGIC)
    except InvalidTag:
        raise ValueError("Incorrect passphrase or damaged file") from None
    return validate(json.loads(raw))


def save(path, password, data):
    raw = json.dumps(validate(data), sort_keys=True).encode("ascii")
    salt, nonce = os.urandom(16), os.urandom(12)
    blob = MAGIC + salt + nonce + cipher(password, salt).encrypt(nonce, raw, MAGIC)
    # Exclusive creation protects earlier good copies, including through symlinks.
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    if load(path, password) != data:
        raise ValueError("Backup verification failed")
