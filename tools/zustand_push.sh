#!/usr/bin/env bash
# Nutzung: tools/zustand_push.sh <ordner> <nachricht>
# Committet Aenderungen im Zustandsordner und pusht. Wird der Push abgelehnt, weil ein
# paralleler Lauf schneller war, wird dessen Stand (origin/zustand) per clips.zustand_merge
# mit dem eigenen zusammengefuehrt, neu committet und erneut gepusht (bis zu 5 Versuche).
# Es gibt kein Rebase mehr, das bei einem Konflikt den eigenen Stand verwerfen wuerde.
set -u

if [ "$#" -ne 2 ]; then
  echo "Nutzung: $0 <ordner> <nachricht>" >&2
  exit 2
fi

# Unter Git Bash (Windows) braucht Python Pfade im Windows-Format; sonst bleibt der Pfad wie er ist.
winpfad() { cygpath -m "$1" 2>/dev/null || echo "$1"; }

projekt="$(cd "$(dirname "$0")/.." && pwd)"
python="${PYTHON:-python}"
nachricht="$2"

cd "$1" || exit 1
ordner="$(pwd)"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

git add -A
if git diff --cached --quiet; then
  # Nichts Neues im Arbeitsbaum, aber vielleicht ein frueherer Commit, der nie gepusht wurde.
  voraus="$(git rev-list --count '@{upstream}..HEAD' 2>/dev/null || echo 0)"
  if [ "${voraus:-0}" -eq 0 ]; then
    echo "Keine Aenderungen am Zustand."
    exit 0
  fi
else
  git commit -q -m "$nachricht" || exit 1
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

zweig="$(git rev-parse --abbrev-ref HEAD)"

for versuch in 1 2 3 4 5; do
  if git push -q origin "HEAD:$zweig"; then
    exit 0
  fi
  if [ "$versuch" -eq 5 ]; then
    break
  fi
  echo "Push abgelehnt (Versuch $versuch), fuehre den Stand von origin/$zweig ein." >&2
  git fetch -q origin "$zweig" || { sleep 2; continue; }
  rm -rf "$tmp/fremd"
  mkdir -p "$tmp/fremd"
  git archive "origin/$zweig" | tar -x -C "$tmp/fremd" || exit 1
  # Eigener Stand ist der Arbeitsbaum; das Ergebnis der Zusammenfuehrung landet dort.
  (cd "$projekt" && "$python" -m clips.zustand_merge "$(winpfad "$ordner")" "$(winpfad "$tmp/fremd")") || exit 1
  git reset -q --soft "origin/$zweig" || exit 1
  git add -A
  if git diff --cached --quiet; then
    echo "Zustand entspricht schon origin/$zweig."
    exit 0
  fi
  git commit -q -m "$nachricht" || exit 1
done
echo "Push des Zustands fehlgeschlagen." >&2
exit 1
