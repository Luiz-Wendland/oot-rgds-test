#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/ZeldaOoT"
mkdir -p saves
export SDL_KMSDRM_FIRST="${SDL_KMSDRM_FIRST:-DSI-2}"
exec ./oot "$@" >log.txt 2>&1
