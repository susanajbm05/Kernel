#!/bin/bash

LFS="${1:-/mnt/lfs}"
faltantes=0

echo "======================================"
echo " ONYX OS - KRN-014"
echo " Verificacion de servicios"
echo "======================================"

if ! mountpoint -q "$LFS"; then
    echo "[ERROR] LFS no esta montado."
    exit 2
fi

verificar() {
    if [ -e "$LFS/$1" ]; then
        echo "[OK] $1"
    else
        echo "[FALTA] $1"
        faltantes=$((faltantes + 1))
    fi
}

echo ""
echo "=== D-BUS ==="

verificar usr/bin/dbus-daemon
verificar usr/bin/dbus-send
verificar usr/lib/systemd/system/dbus.service
verificar usr/lib/systemd/system/dbus.socket
verificar usr/share/dbus-1/system.conf
verificar usr/share/dbus-1/session.conf

echo ""
echo "=== UDEV ==="

verificar usr/bin/udevadm
verificar usr/lib/systemd/systemd-udevd
verificar usr/lib/systemd/system/systemd-udevd.service
verificar usr/lib/udev/rules.d/50-udev-default.rules
verificar usr/lib/udev/rules.d/60-input-id.rules
verificar usr/lib/udev/rules.d/70-uaccess.rules
verificar usr/lib/udev/rules.d/71-seat.rules

echo ""
echo "=== LOGIND ==="

verificar usr/bin/loginctl
verificar usr/lib/systemd/systemd-logind
verificar usr/lib/systemd/system/systemd-logind.service
verificar etc/systemd/logind.conf

echo ""
echo "======================================"
echo "Componentes faltantes: $faltantes"

if [ "$faltantes" -eq 0 ]; then
    echo "[OK] Verificacion completada."
    exit 0
else
    echo "[ERROR] Existen componentes faltantes."
    exit 1
fi
