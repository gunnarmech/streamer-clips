"""Verschluesselte Ablage des TikTok-Tokenpaars (Fernet) im Zustandsordner."""

import json
from pathlib import Path

from cryptography.fernet import Fernet


def schreiben(daten: dict, pfad: Path, schluessel: str) -> None:
    token = Fernet(schluessel.encode()).encrypt(json.dumps(daten).encode("utf-8"))
    Path(pfad).write_bytes(token)


def lesen(pfad: Path, schluessel: str) -> dict | None:
    pfad = Path(pfad)
    if not pfad.exists():
        return None
    klar = Fernet(schluessel.encode()).decrypt(pfad.read_bytes())
    return json.loads(klar.decode("utf-8"))
