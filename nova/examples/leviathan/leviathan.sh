#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
room=${HALVETH_LEVIATHAN_HOME:-"$HOME/.local/share/halveth/leviathan"}
if [[ $# == 0 ]]; then set -- --help; fi
export PYTHONUTF8=1
for interpreter in python3 python; do
  if command -v "$interpreter" >/dev/null 2>&1 &&
      "$interpreter" -c 'import sys; raise SystemExit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    exec "$interpreter" -B "$here/client.py" --workspace "$room" "$@"
  fi
done
printf '%s\n' 'LEVIATHAN benötigt Python ab 3.11 (python3 oder python).' >&2
exit 2
