#!/bin/bash
# Album starter. Drag your photo folder in. First time: rates and builds. Next times: opens where you stopped.
# Extra options for the first build, for example:  ALBUM_FLAGS="--junk strict --pdf-size share" bash start.sh
cd "$(dirname "$0")" || exit 1
if [ -f .venv/bin/activate ]; then source .venv/bin/activate; PY=python; else PY=python3; fi

echo
echo "Drag your trip photo FOLDER (or an existing .album folder, or an album PDF) into this window, then press Enter:"
IFS= read -r raw
# Finder adds backslashes before spaces/brackets and a trailing space. Clean that up.
target=$(printf '%s' "$raw" | sed -e 's/\\\(.\)/\1/g' -e "s/^['\"]//" -e "s/['\"]*[[:space:]]*$//" -e 's/^[[:space:]]*//')
target="${target/#\~/$HOME}"
if [ ! -e "$target" ]; then
  echo
  echo "That does not exist: [$target]"
  echo "Tip: open Finder, find the folder with your trip photos, and drag that folder icon here."
  exit 1
fi

title_arg=()
if [ -d "$target" ] && ! ls "$target"/*.album >/dev/null 2>&1 && [ ! -f "$target/album.json" ]; then
  default=$(basename "$target")
  echo
  echo "Album title (press Enter for '$default'):"
  IFS= read -r title
  title=${title:-$default}
  title_arg=(--title "$title")
fi

echo
echo "The album and PDF are saved inside your photo folder. Press Ctrl+C when you are done editing."
$PY -m album open "$target" "${title_arg[@]}" $ALBUM_FLAGS
