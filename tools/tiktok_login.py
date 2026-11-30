"""Einmaliger lokaler TikTok-Login (Desktop-Flow). Der Refresh-Token wird nie ausgegeben,
sondern direkt als GitHub-Secret TIKTOK_REFRESH_START gesetzt.

Nutzung: python tools/tiktok_login.py
Liest TIKTOK_CLIENT_KEY und TIKTOK_CLIENT_SECRET aus .env im Projekt.
"""

import base64
import hashlib
import os
import secrets
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("GITHUB_REPOSITORY") or "gunnarmech/streamer-clips"
PORT = 8723
REDIRECT = f"http://localhost:{PORT}/callback/"
SCOPES = "user.info.basic,video.upload"


def env_lesen(pfad: Path) -> dict[str, str]:
    werte: dict[str, str] = {}
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if "=" in zeile and not zeile.lstrip().startswith("#"):
            name, wert = zeile.split("=", 1)
            werte[name.strip()] = wert.strip()
    return werte


def challenge(verifier: str) -> str:
    # TikTok Desktop verlangt den Hex-SHA256 des Verifiers, nicht base64url.
    return hashlib.sha256(verifier.encode()).hexdigest()


def code_abwarten(url: str, state: str) -> str:
    ergebnis: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            if not u.path.startswith("/callback"):
                self.send_response(404)
                self.end_headers()
                return
            q = parse_qs(u.query)
            if q.get("code") and q.get("state", [""])[0] == state:
                ergebnis["code"] = q["code"][0]
                text = "Verbunden. Dieses Fenster kann geschlossen werden."
            else:
                ergebnis["fehler"] = (q.get("error_description") or q.get("error") or ["state"])[0]
                text = "Anmeldung fehlgeschlagen."
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<h2>{text}</h2>".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("localhost", PORT), Handler)
    print(f"Browser oeffnet sich. Falls nicht, diese Adresse oeffnen:\n{url}")
    webbrowser.open(url)
    server.handle_request()
    server.server_close()
    if "code" not in ergebnis:
        raise SystemExit(f"Login abgebrochen: {ergebnis.get('fehler', 'unbekannt')}")
    return ergebnis["code"]


def main() -> None:
    env = env_lesen(ROOT / ".env")
    key, secret = env.get("TIKTOK_CLIENT_KEY"), env.get("TIKTOK_CLIENT_SECRET")
    if not key or not secret:
        raise SystemExit("TIKTOK_CLIENT_KEY und TIKTOK_CLIENT_SECRET fehlen in .env")
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip("=")[:64]
    state = secrets.token_hex(16)
    url = "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": key, "response_type": "code", "scope": SCOPES, "redirect_uri": REDIRECT,
        "state": state, "code_challenge": challenge(verifier), "code_challenge_method": "S256",
    })
    code = code_abwarten(url, state)
    antwort = requests.post(
        "https://open.tiktokapis.com/v2/oauth/token/",
        data={
            "client_key": key, "client_secret": secret, "grant_type": "authorization_code",
            "code": code, "redirect_uri": REDIRECT, "code_verifier": verifier,
        },
        timeout=60,
    )
    daten = antwort.json()
    token = daten.get("refresh_token")
    if not token:
        raise SystemExit(f"Token-Fehler: {daten.get('error', 'unbekannt')} {daten.get('error_description', '')}")
    ergebnis = subprocess.run(
        ["gh", "secret", "set", "TIKTOK_REFRESH_START", "--repo", REPO],
        input=token, text=True, encoding="utf-8", capture_output=True,
    )
    if ergebnis.returncode != 0:
        raise SystemExit("gh secret set fehlgeschlagen (Token nicht gespeichert)")
    print(f"TIKTOK_REFRESH_START gesetzt (Scopes: {daten.get('scope', '?')})")


if __name__ == "__main__":
    sys.exit(main())
