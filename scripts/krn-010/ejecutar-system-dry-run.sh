#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

[[ $# == 0 ]] || error "Este lanzador no recibe argumentos."

raiz=/mnt/onyx
argumentos=(--dry-run --system-config
    --root "$raiz"
    --device /dev/sda1
    --uuid 35aff4c3-b09a-4f70-ba0c-ee1608655e6d
    --hostname onyx)

for argumento in "${argumentos[@]}"; do
    [[ $argumento != *$'\r'* ]] || error "Se detectó un retorno de carro en los argumentos."
done

opciones=$(findmnt --noheadings --raw --output VFS-OPTIONS --mountpoint "$raiz") ||
    error "$raiz debe ser un punto de montaje exacto."
[[ -n $opciones && $opciones != *$'\n'* && ",$opciones," == *,ro,* ]] ||
    error "$raiz debe estar montado en solo lectura."

for archivo in /tmp/configurar-lfs.sh /tmp/configurar_lfs.py; do
    [[ -f $archivo && -r $archivo && ! -L $archivo ]] ||
        error "Falta un archivo regular legible en $archivo."
done

exec sudo /bin/bash /tmp/configurar-lfs.sh "${argumentos[@]}"
