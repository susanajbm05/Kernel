#!/usr/bin/env bash
# KRN-015 - Verificación de DRM/KMS, Mesa, entrada y dispositivos gráficos en ONYX.
# Solo lectura: no modifica configuración, servicios ni permisos.
set -uo pipefail
export LC_ALL=C
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

fallos=0
pendientes=0
ok() { printf '[OK] %s\n' "$*"; }
falta() { printf '[FALTA] %s\n' "$*"; fallos=$((fallos + 1)); }
revisar() { printf '[REVISAR] %s\n' "$*"; pendientes=$((pendientes + 1)); }
seccion() { printf '\n=== %s ===\n' "$*"; }

[[ $EUID == 0 ]] || revisar "Ejecuta con sudo para leer dmesg, ACL y estado completo."
printf 'KRN-015 | %s | %s\n' \
    "$(date --iso-8601=seconds 2>/dev/null || date)" "$(uname -srm)"

seccion "Identidad del sistema"
if [[ $(ps -p 1 -o comm= 2>/dev/null) == systemd ]]; then
    ok "systemd es PID 1."
else
    falta "PID 1 no es systemd."
fi
printf '[INFO] systemctl is-system-running: %s\n' "$(systemctl is-system-running 2>&1)"
printf '[INFO] Kernel: %s\n' "$(uname -r)"
printf '[INFO] /etc/os-release:\n'
cat /etc/os-release 2>&1 || revisar "/etc/os-release ausente."
printf '\nUnidades fallidas:\n'
systemctl --failed --no-legend --no-pager 2>&1 || true

seccion "Servicios de dispositivos y sesiones"
for unidad in systemd-udevd.service systemd-logind.service; do
    activa=$(systemctl is-active "$unidad" 2>&1)
    habilitada=$(systemctl is-enabled "$unidad" 2>&1)
    printf '[INFO] %s | enabled=%s | active=%s\n' "$unidad" "$habilitada" "$activa"
    [[ $activa == active ]] || falta "$unidad no está activa."
    case $unidad in
        systemd-logind.service)
            [[ $habilitada == static || $habilitada == enabled ||
               $habilitada == indirect ]] ||
                revisar "$unidad tiene un estado de habilitación inesperado." ;;
        systemd-udevd.service)
            [[ $habilitada == static || $habilitada == enabled ||
               $habilitada == indirect ]] ||
                revisar "$unidad tiene un estado de habilitación inesperado." ;;
    esac
done
printf '\n[INFO] systemd-udevd.service:\n'
systemctl status systemd-udevd.service --no-pager -n 20 2>&1 || true
printf '\n[INFO] systemd-logind.service:\n'
systemctl status systemd-logind.service --no-pager -n 20 2>&1 || true

seccion "DRM/KMS en el kernel"
CONFIG_KERNEL=/boot/config-$(uname -r)
if [[ ! -r $CONFIG_KERNEL ]]; then
    CONFIG_KERNEL=$(ls -1 /boot/config-* 2>/dev/null | tail -n 1 || true)
fi
if [[ -n $CONFIG_KERNEL && -r $CONFIG_KERNEL ]]; then
    printf '[INFO] Configuración: %s\n' "$CONFIG_KERNEL"
    for simbolo in CONFIG_DRM CONFIG_DRM_KMS_HELPER CONFIG_INPUT \
        CONFIG_INPUT_EVDEV; do
        valor=$(grep -E "^${simbolo}=(y|m)$" "$CONFIG_KERNEL" || true)
        if [[ -n $valor ]]; then
            ok "$valor"
        else
            falta "El kernel no habilita $simbolo."
        fi
    done
    printf '\n[INFO] Controladores DRM/KMS habilitados:\n'
    grep -E '^CONFIG_DRM_[A-Z0-9_]+=(y|m)$' "$CONFIG_KERNEL" 2>/dev/null |
        sed 's/^/  /' || true
else
    revisar "No existe $CONFIG_KERNEL; usa /proc/config.gz o revisa la configuración del kernel."
fi
printf '\n[INFO] Módulos DRM cargados:\n'
lsmod 2>/dev/null | awk 'NR == 1 || /drm|i915|amdgpu|radeon|nouveau|virtio_gpu|vmwgfx/'
printf '\n[INFO] dmesg DRM (últimas 40 líneas):\n'
dmesg 2>/dev/null | grep -iE 'drm|kms|i915|amdgpu|nouveau|virtio_gpu|vmwgfx' |
    tail -n 40 || revisar "No se pudo leer dmesg."

seccion "Tarjetas y conectores"
if [[ -d /sys/class/drm ]]; then
    for tarjeta in /sys/class/drm/card[0-9]*; do
        [[ -e $tarjeta ]] || continue
        [[ $(basename "$tarjeta") == *-* ]] && continue
        printf '[INFO] %s | status=%s\n' "$(basename "$tarjeta")" \
            "$(cat "$tarjeta/status" 2>/dev/null || echo desconocido)"
    done
    printf '\n[INFO] Conectores:\n'
    conectados=0
    for conector in /sys/class/drm/card[0-9]*-*; do
        [[ -e $conector ]] || continue
        estado=$(cat "$conector/status" 2>/dev/null || echo desconocido)
        printf '  %s: %s\n' "$(basename "$conector")" "$estado"
        [[ $estado == connected ]] && conectados=$((conectados + 1))
    done
    if (( conectados > 0 )); then
        ok "$conectados conector(es) conectado(s)."
    else
        revisar "Ningún conector aparece conectado; puede ser una VM sin pantalla."
    fi
else
    falta "No existe /sys/class/drm."
fi

seccion "Dispositivos /dev/dri"
if [[ -d /dev/dri ]]; then
    ls -l /dev/dri 2>&1 || true
    for nodo in /dev/dri/card[0-9]* /dev/dri/renderD[0-9]*; do
        [[ -e $nodo ]] || continue
        if [[ -r $nodo && -w $nodo ]]; then
            ok "$nodo existe y es legible y escribible por root."
        else
            revisar "$nodo no es legible y escribible por root."
        fi
        printf '[INFO] udevadm info %s:\n' "$nodo"
        udevadm info --query=property --name="$nodo" 2>/dev/null |
            grep -E '^(DEVNAME|DEVTYPE|ID_SEAT|TAGS|MAJOR|MINOR)=' |
            sed 's/^/  /' || true
        if command -v getfacl >/dev/null 2>&1; then
            printf '[INFO] ACL de %s:\n' "$nodo"
            getfacl -p "$nodo" 2>/dev/null | sed 's/^/  /' || true
        fi
    done
    [[ -e /dev/dri/card0 ]] || falta "No existe /dev/dri/card0."
    [[ -e /dev/dri/renderD128 ]] || revisar "No existe /dev/dri/renderD128."
else
    falta "No existe /dev/dri."
fi

seccion "Entrada"
if [[ -d /dev/input ]]; then
    ls -l /dev/input 2>&1 || true
    eventos=$(find /dev/input -maxdepth 1 -name 'event*' 2>/dev/null | wc -l)
    if (( eventos > 0 )); then
        ok "$eventos dispositivo(s) /dev/input/event* presentes."
    else
        falta "No hay /dev/input/event*."
    fi
    printf '\n[INFO] udevadm info de los primeros eventos:\n'
    for nodo in /dev/input/event*; do
        [[ -e $nodo ]] || continue
        printf '  %s: %s\n' "$nodo" \
            "$(udevadm info --query=property --name="$nodo" 2>/dev/null |
                awk -F= '/^(ID_INPUT|ID_SEAT|TAGS)=/ {printf "%s ", $2}')"
    done
    if command -v libinput >/dev/null 2>&1; then
        printf '\n[INFO] libinput list-devices:\n'
        libinput list-devices 2>&1 || revisar "libinput list-devices falló."
    else
        revisar "libinput no está instalado; no se pueden enumerar dispositivos."
    fi
else
    falta "No existe /dev/input."
fi

seccion "Mesa y bibliotecas"
if command -v ldconfig >/dev/null 2>&1; then
    for biblioteca in libdrm.so.2 libEGL.so.1 libGLESv2.so.2 libgbm.so.1 \
        libinput.so.10 libevdev.so.2; do
        if ldconfig -p 2>/dev/null | grep -q "$biblioteca"; then
            ok "ldconfig encuentra $biblioteca."
        else
            falta "ldconfig no encuentra $biblioteca."
        fi
    done
fi
for herramienta in glxinfo eglinfo vulkaninfo; do
    if command -v "$herramienta" >/dev/null 2>&1; then
        printf '\n[INFO] %s:\n' "$herramienta"
        case $herramienta in
            glxinfo) glxinfo -B 2>&1 | head -n 30 ;;
            eglinfo) eglinfo -B 2>&1 | head -n 30 ;;
            vulkaninfo) vulkaninfo --summary 2>&1 | head -n 30 ;;
        esac
    else
        revisar "$herramienta no está instalado; la comprobación de la API queda pendiente."
    fi
done
printf '\n[INFO] Controladores DRI:\n'
ls -1 /usr/lib/dri/*_dri.so /usr/lib64/dri/*_dri.so 2>/dev/null |
    sed 's/^/  /' || revisar "No se encontraron controladores DRI."

seccion "Asientos y sesiones"
printf '[INFO] loginctl list-sessions:\n'
loginctl list-sessions --no-pager 2>&1 || revisar "loginctl no disponible."
printf '\n[INFO] loginctl seat-status:\n'
loginctl seat-status 2>&1 || revisar "No hay asientos visibles."
printf '\n[INFO] Grupos de entrada:\n'
getent group video input render 2>/dev/null || true
printf '[INFO] Sesiones y usuario:\n'
loginctl list-users --no-pager 2>&1 || true

seccion "Resumen"
printf 'Fallos: %s | Puntos por revisar: %s\n' "$fallos" "$pendientes"
printf 'Copia esta salida a un archivo externo y redacta datos sensibles antes de adjuntarla.\n'
if (( fallos > 0 )); then
    exit 2
fi
exit 0
