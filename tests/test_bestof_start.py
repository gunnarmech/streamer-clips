"""Exitcode und Log der geplanten Aufgabe (tools/bestof_start.ps1, clips.bestof_lauf --log)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJEKT = Path(__file__).resolve().parent.parent
START = PROJEKT / "tools" / "bestof_start.ps1"
POWERSHELL = shutil.which("powershell")

pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="powershell fehlt")


def _start(tmp_path, skript: str):
    datei = tmp_path / "fake.py"
    datei.write_text(skript, encoding="utf-8")
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(START),
         "-Python", sys.executable, "-Projekt", str(tmp_path), "-Argumente", str(datei)],
        capture_output=True, text=True,
    )


@pytest.mark.parametrize("code", [0, 1, 3])
def test_start_reicht_exitcode_durch(tmp_path, code):
    r = _start(tmp_path, f"import sys\nsys.stderr.write('Hinweis auf stderr\\n')\nsys.exit({code})\n")
    assert r.returncode == code
    # PowerShell sieht die Ausgabe des Laufs nicht: keine NativeCommandError-Huelle.
    assert "NativeCommandError" not in r.stdout + r.stderr


def test_log_umleiten_schreibt_utf8_und_faengt_kindprozesse(tmp_path):
    code = (
        "import subprocess, sys\n"
        "from pathlib import Path\n"
        "from clips import bestof_lauf\n"
        f"bestof_lauf.log_umleiten(Path(r'{tmp_path / 'logs'}'))\n"
        "print('Gruesse aus dem Lauf: \u00e4\u00f6\u00fc')\n"
        "print('Fehlerzeile', file=sys.stderr)\n"
        "subprocess.run([sys.executable, '-c', 'import sys; print(\"vom Kind\"); print(\"Kind stderr\", file=sys.stderr)'])\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=PROJEKT, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    logs = list((tmp_path / "logs").glob("bestof-*.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    for erwartet in ("Gruesse aus dem Lauf: \u00e4\u00f6\u00fc", "Fehlerzeile", "vom Kind", "Kind stderr"):
        assert erwartet in text
    assert "CategoryInfo" not in text and "NativeCommandError" not in text
