#!/bin/bash

set -euo pipefail

LFS="${LFS:-/mnt/lfs}"
KERNEL_VERSION="7.1.8"
MODULE_DIR="$LFS/lib/modules/$KERNEL_VERSION"
CONFIG="$LFS/boot/config-$KERNEL_VERSION"

echo "======================================"
echo " KRN-011 - Validación del kernel Linux"
echo " LFS: $LFS"
echo " Kernel: $KERNEL_VERSION"
echo "======================================"
echo

check_file() {
    if [ -f "$1" ]; then
        echo "[OK] $1"
    else
        echo "[FALTA] $1"
        exit 1
    fi
}

check_dir() {
    if [ -d "$1" ]; then
        echo "[OK] $1"
    else
        echo "[FALTA] $1"
        exit 1
    fi
}

echo "===== ARCHIVOS DEL KERNEL ====="
check_file "$LFS/boot/vmlinuz-$KERNEL_VERSION-onyx"
check_file "$LFS/boot/System.map-$KERNEL_VERSION"
check_file "$CONFIG"

echo
echo "===== MÓDULOS ====="
check_dir "$MODULE_DIR"

KO_COUNT="$(find "$MODULE_DIR" -type f -name '*.ko' | wc -l)"

if [ "$KO_COUNT" -gt 0 ]; then
    echo "[OK] Se encontraron $KO_COUNT módulos .ko"
else
    echo "[FALTA] No se encontraron módulos .ko"
    exit 1
fi

check_file "$MODULE_DIR/modules.dep"

FIRST_MODULE="$(find "$MODULE_DIR" -type f -name '*.ko' | head -n 1)"

if command -v modinfo >/dev/null 2>&1; then
    if modinfo "$FIRST_MODULE" >/dev/null 2>&1; then
        echo "[OK] modinfo puede inspeccionar módulos"
    else
        echo "[ERROR] modinfo no pudo inspeccionar: $FIRST_MODULE"
        exit 1
    fi
else
    echo "[ERROR] modinfo no está disponible en el sistema anfitrión"
    exit 1
fi

echo
echo "===== CONFIGURACIÓN DRM ====="

grep -q '^CONFIG_DRM=y' "$CONFIG" &&
    echo "[OK] CONFIG_DRM=y" ||
    { echo "[FALTA] CONFIG_DRM=y"; exit 1; }

grep -q '^CONFIG_DRM_SIMPLEDRM=y' "$CONFIG" &&
    echo "[OK] CONFIG_DRM_SIMPLEDRM=y" ||
    { echo "[FALTA] CONFIG_DRM_SIMPLEDRM=y"; exit 1; }

grep -q '^CONFIG_DRM_VMWGFX=y' "$CONFIG" &&
    echo "[OK] CONFIG_DRM_VMWGFX=y" ||
    { echo "[FALTA] CONFIG_DRM_VMWGFX=y"; exit 1; }

grep -q '^CONFIG_FRAMEBUFFER_CONSOLE=y' "$CONFIG" &&
    echo "[OK] CONFIG_FRAMEBUFFER_CONSOLE=y" ||
    { echo "[FALTA] CONFIG_FRAMEBUFFER_CONSOLE=y"; exit 1; }

echo
echo "[OK] Validación KRN-011 completada correctamente."
