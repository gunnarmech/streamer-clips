#!/usr/bin/env bash
# Nutzung: tools/zustand_push.sh <ordner> <nachricht>
# Committet Aenderungen im Zustandsordner und pusht; bei Ablehnung bis zu 5 Mal
# pull --rebase und erneut pushen.
set -u

if [ "$#" -ne 2 ]; then
  echo "Nutzung: $0 <ordner> <nachricht>" >&2
  exit 2
fi

cd "$1" || exit 1
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

git add -A
if git diff --cached --quiet; then
  echo "Keine Aenderungen am Zustand."
  exit 0
fi
git commit -m "$2" || exit 1

for versuch in 1 2 3 4 5 6; do
  if git push; then
    exit 0
  fi
  if [ "$versuch" -eq 6 ]; then
    break
  fi
  git pull --rebase || exit 1
done
echo "Push des Zustands fehlgeschlagen." >&2
exit 1
