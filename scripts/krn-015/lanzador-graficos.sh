#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

modo=${1-}
case $modo in
    dry-run|apply|diagnose) ;;
    *) error "Usa uno de los lanzadores ejecutar-graficos-*.sh o diagnostico-graficos.sh." ;;
esac
shift

for argumento in "$@"; do
    case $argumento in
        --dry-run|--apply|--diagnose)
            error "El modo se selecciona con el lanzador, no con $argumento." ;;
    esac
done

base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
for archivo in "$base/configurar-graficos.sh" "$base/graficos_lfs.py"; do
    [[ -f $archivo && -r $archivo && ! -L $archivo ]] ||
        error "Falta un archivo regular legible en $archivo."
done
command -v python3 >/dev/null || error "Falta python3."

if [[ $modo == apply ]]; then
    [[ $EUID == 0 && -t 0 && -t 1 ]] ||
        error "Ejecuta con sudo desde una terminal interactiva."
fi

exec /bin/bash "$base/configurar-graficos.sh" "--$modo" "$@"
