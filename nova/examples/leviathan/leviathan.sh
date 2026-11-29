#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
room=${HALVETH_LEVIATHAN_HOME:-"$HOME/.local/share/halveth/leviathan"}
if [[ $# == 0 ]]; then set -- --help; fi
export PYTHONUTF8=1
exec python -B "$here/client.py" --workspace "$room" "$@"
