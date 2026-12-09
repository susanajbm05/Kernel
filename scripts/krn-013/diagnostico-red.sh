#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if [[ $# == 1 && $1 != --* ]]; then
    set -- --root "$1"
fi
exec /bin/bash "$base/lanzador-red.sh" diagnose "$@"
