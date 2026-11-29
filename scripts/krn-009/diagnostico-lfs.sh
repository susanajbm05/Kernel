#!/usr/bin/env bash

set -Eeuo pipefail
export LC_ALL=C

# ==========================================================
# KRN-009 - Diagnostico y validacion de la base LFS
# Inspeccion de solo lectura. No instala ni modifica LFS.
# ==========================================================

UUID_ESPERADO="35aff4c3-b09a-4f70-ba0c-ee1608655e6d"
MNT="/mnt/lfs-krn009-ro"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DOC_DIR="$REPO_DIR/docs/lfs/krn-009"

FECHA="$(date +%Y%m%d-%H%M%S)"
REPORT="$DOC_DIR/evidencia-$FECHA.txt"

MONTADO_POR_SCRIPT=false

limpiar() {
    if [[ "$MONTADO_POR_SCRIPT" == true ]] && mountpoint -q "$MNT"; then
        echo
        echo "========== LIMPIEZA =========="
        echo "Desmontando el sistema LFS..."
        if sudo umount "$MNT"; then
            echo "Desmontaje correcto."
        else
            echo "ADVERTENCIA: no se pudo desmontar $MNT."
            echo "Revisa el montaje manualmente."
        fi
    fi
}

trap limpiar EXIT

error() {
    echo "ERROR: $*" >&2
    exit 1
}

echo "========== KRN-009 =========="
echo "Diagnostico de la base Linux From Scratch"
echo "Fecha: $(date)"
echo

# Comprobar dependencias del anfitrion.
for herramienta in sudo blkid mount mountpoint findmnt df find file readlink tee; do
    command -v "$herramienta" >/dev/null 2>&1 ||
        error "No se encuentra la herramienta: $herramienta"
done

# Solicitar autenticacion antes de comenzar.
sudo -v || error "No fue posible obtener permisos administrativos."

# Preparar carpeta e informe en el repositorio anfitrion.
mkdir -p "$DOC_DIR"
exec > >(tee "$REPORT") 2>&1

echo "Informe: $REPORT"
echo

# Identificar la particion por UUID.
echo "========== 1. IDENTIFICACION DE PARTICION =========="

UUID_ACTUAL="$(sudo blkid -s UUID -o value "/dev/disk/by-uuid/$UUID_ESPERADO" 2>/dev/null || true)"

if [[ "$UUID_ACTUAL" != "$UUID_ESPERADO" ]]; then
    error "No se pudo validar la particion con el UUID esperado."
fi

DISPOSITIVO="$(readlink -f "/dev/disk/by-uuid/$UUID_ESPERADO")"

echo "UUID esperado: $UUID_ESPERADO"
echo "UUID actual:   $UUID_ACTUAL"
echo "Dispositivo:   $DISPOSITIVO"

# Preparar punto de montaje sin ocupar directorios ajenos.
echo
echo "========== 2. MONTAJE DE SOLO LECTURA =========="

sudo mkdir -p "$MNT"

if mountpoint -q "$MNT"; then
    echo "Ya existe un montaje en $MNT."

    ORIGEN="$(findmnt -n -o SOURCE --target "$MNT")"
    TIPO="$(findmnt -n -o FSTYPE --target "$MNT")"
    OPCIONES="$(findmnt -n -o OPTIONS --target "$MNT")"
    ORIGEN_REAL="$(readlink -f "$ORIGEN")"

    [[ "$TIPO" == "ext4" ]] ||
        error "El montaje existente no es de tipo ext4."

    [[ "$ORIGEN_REAL" == "$DISPOSITIVO" ]] ||
        error "El montaje existente corresponde a otro dispositivo."

    [[ ",$OPCIONES," == *,ro,* ]] ||
        error "El montaje existente no es de solo lectura."

    [[ ",$OPCIONES," == *,norecovery,* ]] ||
        error "El montaje existente no tiene norecovery."

    echo "Montaje previo validado. El script no lo desmontará."
else
    if [[ -n "$(sudo find "$MNT" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
        error "El punto de montaje no está vacío."
    fi

    sudo mount -t ext4 -o ro,noload "UUID=$UUID_ESPERADO" "$MNT" ||
        error "No se pudo montar la particion."

    MONTADO_POR_SCRIPT=true
    echo "Montaje realizado por el script."
fi

findmnt --target "$MNT"
df -hT "$MNT"

# Verificar nuevamente origen y opciones.
ORIGEN="$(findmnt -n -o SOURCE --target "$MNT")"
OPCIONES="$(findmnt -n -o OPTIONS --target "$MNT")"

[[ "$(readlink -f "$ORIGEN")" == "$DISPOSITIVO" ]] ||
    error "El origen del montaje no coincide."

[[ ",$OPCIONES," == *,ro,* ]] ||
    error "La particion no esta montada en modo de solo lectura."

[[ ",$OPCIONES," == *,norecovery,* ]] ||
    error "No se confirma la opcion norecovery."

# Inventario de directorios.
echo
echo "========== 3. DIRECTORIOS PRINCIPALES =========="

for ruta in bin boot dev etc home lib lib64 mnt opt proc root run \
            sbin sources sys tmp tools usr var; do
    if [[ -d "$MNT/$ruta" ]]; then
        echo "[OK]       /$ruta"
    else
        echo "[FALTA]    /$ruta"
    fi
done

# Enlaces simbolicos.
echo
echo "========== 4. ENLACES SIMBOLICOS =========="

for ruta in bin sbin lib lib64; do
    ls -ld "$MNT/$ruta" 2>/dev/null || true
done

# Conteo de ejecutables.
echo
echo "========== 5. EJECUTABLES =========="

for ruta in usr/bin usr/sbin tools/bin; do
    if [[ -d "$MNT/$ruta" ]]; then
        cantidad="$(sudo find "$MNT/$ruta" -maxdepth 1 -type f -executable | wc -l)"
        echo "/$ruta: $cantidad ejecutables"
    fi
done

# Herramientas disponibles en rutas conocidas.
echo
echo "========== 6. HERRAMIENTAS =========="

for herramienta in bash sh gcc g++ ld as ar make bison ls cp mv \
                   grep sed awk tar gzip xz chroot systemctl \
                   dbus-daemon udevadm ip lsblk fdisk mkfs.ext4 \
                   useradd passwd grub-install depmod modprobe; do
    encontrado="NO"

    for ruta in bin sbin usr/bin usr/sbin tools/bin; do
        if [[ -x "$MNT/$ruta/$herramienta" ]]; then
            encontrado="SI"
            break
        fi
    done

    printf "%-18s %s\n" "$herramienta" "$encontrado"
done

# Bibliotecas.
echo
echo "========== 7. BIBLIOTECAS =========="

sudo find "$MNT/usr/lib" -maxdepth 2 \
    \( -iname 'libc.so*' -o -iname 'libm.so*' \
       -o -iname 'libstdc++.so*' -o -iname 'libgcc_s.so*' \
       -o -iname '*ncurses*' -o -iname '*tinfo*' \) \
    -printf '%y %p -> %l\n' 2>/dev/null || true

# Enlazador dinamico.
echo
echo "========== 8. ENLAZADOR DINAMICO =========="

if [[ -L "$MNT/lib64/ld-linux-x86-64.so.2" ]]; then
    ls -l "$MNT/lib64/ld-linux-x86-64.so.2"
    readlink -e "$MNT/lib64/ld-linux-x86-64.so.2" || true
else
    echo "No se encontro el enlace esperado."
fi

# Componentes del kernel.
echo
echo "========== 9. COMPONENTES DEL KERNEL =========="

for ruta in boot lib/modules usr/src sources/linux-7.1.8; do
    if [[ -e "$MNT/$ruta" ]]; then
        echo "[OK] /$ruta"
    else
        echo "[FALTA] /$ruta"
    fi
done

# Componentes de systemd, D-Bus y udev.
echo
echo "========== 10. SYSTEMD, DBUS Y UDEV =========="

for ruta in usr/lib/systemd usr/lib/dbus-1 usr/share/dbus-1 \
            usr/bin/systemctl usr/bin/dbus-daemon \
            usr/bin/udevadm usr/lib/udev; do
    if [[ -e "$MNT/$ruta" ]]; then
        echo "[OK] /$ruta"
    else
        echo "[FALTA] /$ruta"
    fi
done

# Fuentes y archivos descargados.
echo
echo "========== 11. FUENTES =========="

DIRECTORIOS="$(find "$MNT/sources" -mindepth 1 -maxdepth 1 -type d | wc -l)"
ARCHIVOS="$(find "$MNT/sources" -mindepth 1 -maxdepth 1 -type f | wc -l)"

echo "Directorios de fuentes: $DIRECTORIOS"
echo "Archivos descargados:   $ARCHIVOS"

find "$MNT/sources" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort

echo
echo "========== 12. CONFIGURACION =========="

sudo find "$MNT/etc" -maxdepth 2 -type f -printf '%p\n' 2>/dev/null | sort

echo
echo "========== 13. RESUMEN =========="

echo "Particion inspeccionada: $DISPOSITIVO"
echo "UUID: $UUID_ACTUAL"
echo "Punto de montaje: $MNT"
echo "Opciones: $(findmnt -n -o OPTIONS --target "$MNT")"
echo "Fuentes extraidas: $DIRECTORIOS"
echo "Archivos descargados: $ARCHIVOS"

echo
echo "Diagnostico finalizado."
echo "Informe guardado en: $REPORT"
