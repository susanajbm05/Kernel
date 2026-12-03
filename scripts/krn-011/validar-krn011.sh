#!/bin/bash

set -e

LFS="${LFS:-/mnt/lfs}"
KERNEL_VERSION="7.1.8"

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
check_file "$LFS/boot/config-$KERNEL_VERSION"

echo
echo "===== MÓDULOS ====="
check_dir "$LFS/lib/modules/$KERNEL_VERSION"

echo
echo "===== CONFIGURACIÓN DRM ====="

CONFIG="$LFS/boot/config-$KERNEL_VERSION"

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
