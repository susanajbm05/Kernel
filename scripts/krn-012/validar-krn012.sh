#!/usr/bin/env bash
set -e

echo "======================================"
echo " KRN-012 - Validación de arranque ONYX"
echo "======================================"

echo
echo "[1] Kernel en ejecución"
uname -r

echo
echo "[2] Hostname"
hostname

echo
echo "[3] Usuario y sesión actual"
whoami
id
tty
echo "HOME=$HOME"
pwd

echo
echo "[4] PID 1"
ps -p 1 -o pid=,comm=,args=
echo "Ejecutable PID 1:"
readlink -f /proc/1/exe

echo
echo "[5] Sistema de archivos raíz"
findmnt --mountpoint / -o TARGET,SOURCE,FSTYPE,UUID,VFS-OPTIONS

echo
echo "[6] Objetivo de arranque por defecto"
systemctl get-default

echo
echo "[7] Estado general de systemd"
systemctl is-system-running

echo
echo "[8] Unidades fallidas"
systemctl --failed

echo
echo "[9] Estado de D-Bus"
systemctl is-active dbus.service

echo
echo "[10] Consola tty1"
systemctl is-active getty@tty1.service

echo
echo "======================================"
echo " Validación KRN-012 finalizada"
echo "======================================"
