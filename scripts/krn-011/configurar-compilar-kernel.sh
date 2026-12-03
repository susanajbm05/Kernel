#!/bin/bash

set -euo pipefail

KERNEL_VERSION="7.1.8"
JOBS="${JOBS:-2}"
KERNEL_DIR="/sources/linux-$KERNEL_VERSION"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSIONED_CONFIG="$REPO_ROOT/configs/krn-011/kernel-$KERNEL_VERSION.config"

echo "============================================"
echo " KRN-011 - Configuración y compilación Kernel"
echo " Kernel Linux: $KERNEL_VERSION"
echo " Trabajos paralelos: $JOBS"
echo " Repositorio: $REPO_ROOT"
echo "============================================"
echo

if [ ! -d "$KERNEL_DIR" ]; then
    echo "[ERROR] No existe $KERNEL_DIR"
    exit 1
fi

if [ ! -f "$VERSIONED_CONFIG" ]; then
    echo "[ERROR] No existe la configuración versionada:"
    echo "        $VERSIONED_CONFIG"
    exit 1
fi

cd "$KERNEL_DIR"

echo "===== CONFIGURACIÓN VERSIONADA ====="

cp -v "$VERSIONED_CONFIG" .config

make olddefconfig

echo "[OK] Configuración versionada aplicada:"
echo "     $VERSIONED_CONFIG"

echo
echo "===== CONFIGURACIÓN DRM / VIRTUALBOX ====="

./scripts/config --enable DRM
./scripts/config --enable DRM_VMWGFX
./scripts/config --enable DRM_SIMPLEDRM
./scripts/config --enable DRM_FBDEV_EMULATION
./scripts/config --enable FRAMEBUFFER_CONSOLE

make olddefconfig

echo "[OK] Configuración del kernel validada."

echo
echo "===== COMPILACIÓN DEL KERNEL ====="

make -j"$JOBS"

if [ ! -f arch/x86/boot/bzImage ]; then
    echo "[ERROR] No se generó arch/x86/boot/bzImage"
    exit 1
fi

echo "[OK] bzImage generado correctamente."

echo
echo "===== INSTALACIÓN DE MÓDULOS ====="

make modules_install

echo
echo "===== INSTALACIÓN EN /boot ====="

cp -v arch/x86/boot/bzImage "/boot/vmlinuz-$KERNEL_VERSION-onyx"
cp -v System.map "/boot/System.map-$KERNEL_VERSION"
cp -v .config "/boot/config-$KERNEL_VERSION"

echo
echo "===== VERIFICACIÓN ====="

test -f "/boot/vmlinuz-$KERNEL_VERSION-onyx"
test -f "/boot/System.map-$KERNEL_VERSION"
test -f "/boot/config-$KERNEL_VERSION"
test -d "/lib/modules/$KERNEL_VERSION"

echo "[OK] Kernel: /boot/vmlinuz-$KERNEL_VERSION-onyx"
echo "[OK] System.map: /boot/System.map-$KERNEL_VERSION"
echo "[OK] Configuración: /boot/config-$KERNEL_VERSION"
echo "[OK] Módulos: /lib/modules/$KERNEL_VERSION"

echo
echo "[OK] KRN-011 completado correctamente."
