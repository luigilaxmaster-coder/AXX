#!/bin/sh
# Render the given films one after another (three segments at a time) and master each one.
cd "$(dirname "$0")/../../.." || exit 1
for f in "$@"; do node docs/film/engine/render.cjs "$f" --jobs 3 && python docs/film/engine/audio.py "$f" || exit 1; done
