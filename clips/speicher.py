import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote


def _gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def hochladen(pfad: Path, repo: str, tag: str = "clips") -> str:
    upload = ["release", "upload", tag, str(pfad), "--clobber", "--repo", repo]
    if _gh(*upload).returncode != 0:
        anlegen = _gh("release", "create", tag, "--repo", repo, "--title", "clips", "--notes", "")
        if anlegen.returncode != 0:
            raise RuntimeError("Release konnte nicht angelegt werden")
        if _gh(*upload).returncode != 0:
            raise RuntimeError("Upload ins Release fehlgeschlagen")
    return f"https://github.com/{repo}/releases/download/{tag}/{quote(pfad.name)}"


def aufraeumen(
    repo: str, tage: int = 4, tag: str = "clips", jetzt: datetime | None = None
) -> list[str]:
    jetzt = jetzt or datetime.now(timezone.utc)
    grenze = jetzt - timedelta(days=tage)
    liste = _gh("api", f"repos/{repo}/releases/tags/{tag}")
    if liste.returncode != 0:
        return []  # Release existiert noch nicht
    geloescht: list[str] = []
    for asset in json.loads(liste.stdout).get("assets", []):
        erstellt = datetime.fromisoformat(asset["created_at"].replace("Z", "+00:00"))
        if erstellt < grenze:
            antwort = _gh("api", "-X", "DELETE", f"repos/{repo}/releases/assets/{asset['id']}")
            if antwort.returncode == 0:
                geloescht.append(asset["name"])
    return geloescht
