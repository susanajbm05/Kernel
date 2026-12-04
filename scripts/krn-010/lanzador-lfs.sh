#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

modo=${1-}
alcance=${2-}
case $modo:$alcance in
    dry-run:general|dry-run:auth|dry-run:system|apply:auth|apply:system) ;;
    *) error "Usa uno de los lanzadores ejecutar-*.sh." ;;
esac
shift 2

uso="--root RUTA --device DISPOSITIVO --uuid UUID"
[[ $alcance != system ]] || uso+=" --hostname NOMBRE"
[[ $modo != apply ]] || uso+=" --apply"
declare -A valores=()
while (( $# )); do
    case $1 in
        --help) printf 'Argumentos: %s\n' "$uso"; exit 0 ;;
        --apply)
            [[ $modo == apply && ! ${valores[apply]+definido} ]] || error "$uso"
            valores[apply]=1
            shift
            ;;
        --root|--device|--uuid|--hostname)
            clave=${1#--}
            [[ ! ${valores[$clave]+definido} && ${2-} && $2 != --* &&
                $2 != *$'\r'* && $2 != *$'\n'* ]] || error "$uso"
            valores[$clave]=$2
            shift 2
            ;;
        *) error "$uso" ;;
    esac
done
raiz=${valores[root]-}
dispositivo=${valores[device]-}
uuid=${valores[uuid]-}
hostname=${valores[hostname]-}
[[ $raiz == /* && $dispositivo == /* &&
    $uuid =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || error "$uso"
if [[ $alcance == system ]]; then
    [[ $hostname =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ && $hostname != localhost ]] ||
        error "Hostname simple inválido. $uso"
else
    [[ -z $hostname ]] || error "$uso"
fi

base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
for archivo in "$base/configurar-lfs.sh" "$base/configurar_lfs.py"; do
    [[ -f $archivo && -r $archivo && ! -L $archivo ]] ||
        error "Falta un archivo regular legible en $archivo."
done

if [[ $modo == apply ]]; then
    [[ ${valores[apply]-} == 1 ]] || error "La escritura requiere --apply."
    [[ $EUID == 0 && -t 0 && -t 1 ]] ||
        error "Ejecuta con sudo desde una terminal interactiva."
    dispositivo=$(realpath -e -- "$dispositivo") || error "No se pudo resolver el dispositivo."
    raiz=$(realpath -e -- "$raiz") || error "No se pudo resolver la raíz."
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
    [[ ${uuid_actual,,} == "${uuid,,}" ]] || error "El UUID del dispositivo no coincide."

    if [[ $alcance == system ]]; then
        printf 'Comprobación previa: %s en %s, ext4, UUID %s, rw.\n' "$dispositivo" "$raiz" "$uuid"
        read -r -p "Confirma el hostname escribiendo $hostname: " confirmacion ||
            error "Hostname sin confirmar."
        [[ $confirmacion == "$hostname" ]] || error "Hostname sin confirmar."
    fi
fi

argumentos=("--$modo" --root "$raiz" --device "$dispositivo" --uuid "${uuid,,}")
case $alcance in
    system) argumentos+=(--system-config --hostname "$hostname") ;;
    auth) argumentos+=(--initialize-auth --preserve-public-auth) ;;
esac
exec /bin/bash "$base/configurar-lfs.sh" "${argumentos[@]}"
