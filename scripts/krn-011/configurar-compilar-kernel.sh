#!/bin/bash

set -e

KERNEL_VERSION="7.1.8"
KERNEL_DIR="/sources/linux-$KERNEL_VERSION"

echo "============================================"
echo " KRN-011 - Configuración y compilación Kernel"
echo " Kernel Linux: $KERNEL_VERSION"
echo "============================================"
echo

if [ ! -d "$KERNEL_DIR" ]; then
    echo "[ERROR] No existe $KERNEL_DIR"
    exit 1
fi

cd "$KERNEL_DIR"

echo "===== CONFIGURACIÓN BASE ====="

if [ ! -f .config ]; then
    echo "[INFO] Generando configuración x86_64 por defecto..."
    make defconfig
else
    echo "[OK] Se encontró una configuración existente."
fi

echo
echo "===== CONFIGURACIÓN DRM / VIRTUALBOX ====="

./scripts/config --enable DRM
./scripts/config --enable DRM_VMWGFX
./scripts/config --enable DRM_SIMPLEDRM
./scripts/config --enable DRM_FBDEV_EMULATION
./scripts/config --enable FRAMEBUFFER_CONSOLE

make olddefconfig

echo "[OK] Configuración del kernel actualizada."

echo
echo "===== COMPILACIÓN DEL KERNEL ====="

make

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
