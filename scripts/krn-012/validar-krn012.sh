#!/usr/bin/env bash
set -e

echo "======================================"
echo " KRN-012 - Validación de arranque ONYX"
echo "======================================"

echo
echo "[1] Kernel"
uname -r

echo
echo "[2] Hostname"
hostname

echo
echo "[3] Usuario actual"
whoami

echo
echo "[4] Sistema de archivos raíz"
findmnt /

echo
echo "[5] Estado general de systemd"
systemctl is-system-running

echo
echo "[6] Unidades fallidas"
systemctl --failed

echo
echo "[7] Estado de D-Bus"
systemctl is-active dbus.service

echo
echo "[8] Consola tty1"
systemctl is-active getty@tty1.service

echo
echo "======================================"
echo " Validación KRN-012 finalizada"
echo "======================================"
