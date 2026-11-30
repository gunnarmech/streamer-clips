"""Integrationstest fuer tools/zustand_push.sh mit echten Git-Repos (lokaler Bare-Remote)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from clips import zustand
from clips.zustand import Zustand

PROJEKT = Path(__file__).resolve().parent.parent
SKRIPT = PROJEKT / "tools" / "zustand_push.sh"


def _bash():
    for kandidat in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")):
        if kandidat and Path(kandidat).exists():
            return kandidat
    return None


BASH = _bash()
pytestmark = pytest.mark.skipif(
    BASH is None or shutil.which("git") is None or shutil.which("tar") is None,
    reason="bash, git oder tar fehlt",
)


def git(ordner, *args):
    return subprocess.run(
        ["git", *args], cwd=ordner, check=True, capture_output=True, text=True
    ).stdout


def push(ordner, nachricht="Zustand"):
    env = {**os.environ, "PYTHON": sys.executable}
    return subprocess.run(
        [BASH, str(SKRIPT), str(ordner), nachricht],
        capture_output=True, text=True, env=env,
    )


def clip(status):
    return {"status": status, "titel": "T"}


@pytest.fixture
def repos(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "zustand", str(remote)], check=True)
    start = tmp_path / "start"
    subprocess.run(["git", "clone", "-q", str(remote), str(start)], check=True, capture_output=True)
    git(start, "checkout", "-q", "-b", "zustand")
    zustand.speichern(Zustand(), start)
    git(start, "add", "-A")
    git(start, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "start")
    git(start, "push", "-q", "origin", "zustand")
    klone = []
    for name in ("eins", "zwei"):
        pfad = tmp_path / name
        subprocess.run(
            ["git", "clone", "-q", "-b", "zustand", str(remote), str(pfad)],
            check=True, capture_output=True,
        )
        klone.append(pfad)
    return remote, klone[0], klone[1]


def test_keine_aenderung_kein_push(repos):
    _, eins, _ = repos
    antwort = push(eins)
    assert antwort.returncode == 0, antwort.stderr


def test_normaler_push(repos):
    remote, eins, _ = repos
    z = Zustand(clips={"a": clip("gemeldet")})
    zustand.speichern(z, eins)
    antwort = push(eins)
    assert antwort.returncode == 0, antwort.stderr
    assert '"a"' in git(remote, "show", "zustand:clips.json")


def test_parallele_laeufe_gehen_nicht_verloren(repos):
    remote, eins, zwei = repos
    # Lauf zwei ist schneller: Upload, Token und Zaehler
    z2 = Zustand(
        clips={"a": clip("hochgeladen")}, uploads=["2026-11-30T10:00:00+00:00"],
        meldungen={"x|2026-11-30": 2},
    )
    zustand.speichern(z2, zwei)
    (zwei / "token.enc").write_bytes(b"token-zwei")
    assert push(zwei).returncode == 0
    # Lauf eins hat den alten Stand ausgecheckt, aendert dieselbe Datei und wird abgelehnt
    z1 = Zustand(
        clips={"a": clip("gemeldet"), "b": clip("gemeldet")}, meldungen={"x|2026-11-30": 1},
    )
    zustand.speichern(z1, eins)
    antwort = push(eins, "Zustand (Suche)")
    assert antwort.returncode == 0, antwort.stderr
    endstand = zustand.laden(_klon(remote, eins.parent / "pruefung"))
    assert endstand.clips["a"]["status"] == "hochgeladen"
    assert endstand.clips["b"]["status"] == "gemeldet"
    assert endstand.uploads == ["2026-11-30T10:00:00+00:00"]
    assert endstand.meldungen == {"x|2026-11-30": 2}
    assert (eins.parent / "pruefung" / "token.enc").read_bytes() == b"token-zwei"
    assert git(remote, "log", "--format=%s", "zustand").splitlines()[0] == "Zustand (Suche)"


def test_marker_geloeschter_bleibt_weg(repos):
    remote, eins, zwei = repos
    # Marker im Remote (Worker) und Clip noch gemeldet
    zustand.speichern(Zustand(clips={"a": clip("gemeldet")}), zwei)
    (zwei / "freigaben").mkdir()
    (zwei / "freigaben" / "a").write_text("2026-11-30T10:00:00Z", encoding="utf-8")
    assert push(zwei).returncode == 0
    git(eins, "pull", "-q")
    # Upload-Lauf in eins: verarbeitet a und loescht den Marker; parallel kommt ein zweiter Marker
    zustand.speichern(Zustand(clips={"a": clip("hochgeladen")}), eins)
    (eins / "freigaben" / "a").unlink()
    git(zwei, "pull", "-q")
    zustand.speichern(Zustand(clips={"a": clip("gemeldet"), "b": clip("gemeldet")}), zwei)
    (zwei / "freigaben" / "b").write_text("2026-11-30T10:05:00Z", encoding="utf-8")
    assert push(zwei).returncode == 0
    antwort = push(eins, "Zustand (Upload)")
    assert antwort.returncode == 0, antwort.stderr
    pruef = _klon(remote, eins.parent / "pruefung")
    assert sorted(p.name for p in (pruef / "freigaben").iterdir()) == ["b"]
    assert zustand.laden(pruef).clips["a"]["status"] == "hochgeladen"


def _klon(remote, ziel):
    subprocess.run(
        ["git", "clone", "-q", "-b", "zustand", str(remote), str(ziel)],
        check=True, capture_output=True,
    )
    return ziel
