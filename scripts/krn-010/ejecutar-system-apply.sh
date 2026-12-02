#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

[[ $# == 0 ]] || error "Este lanzador no recibe argumentos."
[[ $EUID == 0 && -t 0 && -t 1 ]] ||
    error "Ejecuta con sudo desde una terminal interactiva."

raiz=/mnt/onyx
dispositivo=/dev/sda1
uuid=35aff4c3-b09a-4f70-ba0c-ee1608655e6d
hostname=onyx
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

for archivo in "$base/configurar-lfs.sh" "$base/configurar_lfs.py"; do
    [[ -f $archivo && -r $archivo && ! -L $archivo ]] ||
        error "Falta un archivo regular legible en $archivo."
done

[[ -b $dispositivo ]] || error "$dispositivo no es un dispositivo de bloques."
montaje=$(findmnt --noheadings --raw --mountpoint "$raiz" \
    --output SOURCE,FSTYPE,FSROOT,VFS-OPTIONS,FS-OPTIONS) ||
    error "$raiz debe ser un punto de montaje exacto."
[[ -n $montaje && $montaje != *$'\n'* ]] ||
    error "Se esperaba un único montaje para $raiz."
read -r origen tipo subraiz opciones opciones_fs <<< "$montaje"
[[ $origen == "$dispositivo" && $tipo == ext4 && $subraiz == / ]] ||
    error "El montaje debe corresponder a la raíz ext4 completa de $dispositivo."
[[ ,$opciones, == *,rw,* && ,$opciones_fs, == *,rw,* &&
   ,$opciones_fs, != *,noload,* && ,$opciones_fs, != *,norecovery,* ]] ||
    error "$raiz debe estar montado en lectura y escritura con recuperación normal de ext4."
uuid_actual=$(blkid -p -s UUID -o value -- "$dispositivo") ||
    error "No se pudo comprobar el UUID del superblock."
[[ $uuid_actual == "$uuid" ]] || error "El UUID del dispositivo no coincide."

printf 'Comprobación previa: %s en %s, ext4, UUID %s, rw.\n' "$dispositivo" "$raiz" "$uuid"
read -r -p "Confirma el hostname escribiendo $hostname: " confirmacion ||
    error "Hostname sin confirmar."
[[ $confirmacion == "$hostname" ]] || error "Hostname sin confirmar."

exec /bin/bash "$base/configurar-lfs.sh" --apply --system-config \
    --root "$raiz" --device "$dispositivo" --uuid "$uuid" --hostname "$hostname"
