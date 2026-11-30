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
    release_id = json.loads(liste.stdout)["id"]
    # Das Release-Objekt liefert nur die ersten 30 Assets; deshalb seitenweise holen.
    assets = _gh(
        "api", "--paginate", f"repos/{repo}/releases/{release_id}/assets?per_page=100",
        "--jq", ".[] | {id, name, created_at}",
    )
    if assets.returncode != 0:
        return []
    geloescht: list[str] = []
    for zeile in assets.stdout.splitlines():
        if not zeile.strip():
            continue
        asset = json.loads(zeile)
        erstellt = datetime.fromisoformat(asset["created_at"].replace("Z", "+00:00"))
        if erstellt < grenze:
            antwort = _gh("api", "-X", "DELETE", f"repos/{repo}/releases/assets/{asset['id']}")
            if antwort.returncode == 0:
                geloescht.append(asset["name"])
    return geloescht
