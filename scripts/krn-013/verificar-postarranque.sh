#!/usr/bin/env bash
# KRN-013 - Verificación de red, DNS, tiempo y administración en ONYX arrancado.
# Solo lectura: no modifica configuración, servicios ni reloj.
set -uo pipefail
export LC_ALL=C
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

fallos=0
pendientes=0
aprobadas=0
ok() { aprobadas=$((aprobadas + 1)); printf '[OK] %s\n' "$*"; }
falta() { printf '[FALTA] %s\n' "$*"; fallos=$((fallos + 1)); }
revisar() { printf '[REVISAR] %s\n' "$*"; pendientes=$((pendientes + 1)); }
seccion() { printf '\n=== %s ===\n' "$*"; }

[[ $EUID == 0 ]] || revisar "Ejecuta con sudo para leer journal y estado completo."
printf 'KRN-013 | %s | %s\n' "$(date --iso-8601=seconds 2>/dev/null || date)" "$(uname -srm)"

seccion "Identidad del sistema"
if [[ $(ps -p 1 -o comm= 2>/dev/null) == systemd ]]; then
    ok "systemd es PID 1."
else
    falta "PID 1 no es systemd."
fi
printf '[INFO] /proc/1/exe -> %s\n' "$(readlink -f /proc/1/exe 2>/dev/null || echo desconocido)"
printf '[INFO] systemctl is-system-running: %s\n' "$(systemctl is-system-running 2>&1)"
printf '[INFO] hostnamectl: %s\n' "$(hostnamectl --static 2>/dev/null || echo desconocido)"
printf '[INFO] /etc/hostname: %s\n' "$(tr -d '\n' </etc/hostname 2>/dev/null || echo ausente)"
if [[ $(hostnamectl --static 2>/dev/null) == "$(tr -d '\n' </etc/hostname 2>/dev/null)" ]]; then
    ok "El hostname efectivo coincide con /etc/hostname."
else
    revisar "El hostname efectivo difiere de /etc/hostname."
fi
if getent hosts "$(hostname)" >/dev/null 2>&1; then
    ok "El hostname resuelve por NSS."
else
    revisar "El hostname no resuelve por NSS."
fi
printf '\nUnidades fallidas:\n'
systemctl --failed --no-legend --no-pager 2>&1 || true

seccion "Servicios de red, DNS, tiempo y administración"
for unidad in systemd-networkd.service systemd-resolved.service \
    systemd-timesyncd.service systemd-logind.service systemd-journald.service; do
    habilitada=$(systemctl is-enabled "$unidad" 2>&1)
    activa=$(systemctl is-active "$unidad" 2>&1)
    printf '[INFO] %s | enabled=%s | active=%s\n' "$unidad" "$habilitada" "$activa"
    case $unidad in
        systemd-logind.service|systemd-journald.service)
            [[ $habilitada == enabled || $habilitada == static ||
               $habilitada == indirect ]] ||
                revisar "$unidad tiene un estado de habilitación inesperado."
            ;;
        *)
            [[ $habilitada == enabled ]] || revisar "$unidad no está habilitada."
            ;;
    esac
    [[ $activa == active ]] || falta "$unidad no está activa."
done
for unidad in systemd-timedated.service systemd-hostnamed.service systemd-localed.service dbus.socket; do
    printf '[INFO] %s | active=%s\n' "$unidad" "$(systemctl is-active "$unidad" 2>&1)"
done
printf '\n[INFO] Dependencias declaradas:\n'
for unidad in systemd-networkd.service systemd-resolved.service systemd-timesyncd.service; do
    printf '%s\n' "$unidad"
    systemctl show -p WantedBy,RequiredBy,After,Before "$unidad" --no-pager 2>&1 | sed 's/^/  /'
done

seccion "Enlaces y direccionamiento"
printf '\n[INFO] Interfaces:\n'
ip -brief link 2>&1 || falta "No se pudo ejecutar ip."
printf '\n[INFO] Direcciones IPv4:\n'
ip -4 -brief address 2>&1 || true
printf '\n[INFO] Rutas IPv4:\n'
ip -4 route 2>&1 || true
printf '\n[INFO] networkctl list:\n'
networkctl list 2>&1 || falta "No se pudo ejecutar networkctl."
interfaz=$(ip -4 route show default 2>/dev/null |
    awk '{for (i = 1; i <= NF; i++) if ($i == "dev") { print $(i + 1); exit }}')
if [[ -n $interfaz ]]; then
    ok "Interfaz con ruta por defecto: $interfaz."
    printf '\n[INFO] networkctl status %s:\n' "$interfaz"
    networkctl status "$interfaz" --no-pager 2>&1 || true
    printf '\n[INFO] Dirección y ruta de %s:\n' "$interfaz"
    ip -4 address show dev "$interfaz" 2>&1 || true
    ip -4 route show dev "$interfaz" 2>&1 || true
    estado_red=$(networkctl status "$interfaz" --no-pager 2>/dev/null || true)
    if grep -Eq 'State: *(routable|degraded)' <<< "$estado_red"; then
        ok "systemd-networkd indica enlace operativo (routable/degraded)."
    else
        revisar "networkctl no confirma estado operativo para $interfaz."
    fi
    indice=$(cat "/sys/class/net/$interfaz/ifindex" 2>/dev/null || true)
    lease="/run/systemd/netif/leases/$indice"
    ipv4_asignadas=$(ip -o -4 addr show dev "$interfaz" 2>/dev/null |
        awk '{split($4,a,"/");print a[1]}')
    if [[ -n $indice && -r $lease ]]; then
        direccion_lease=$(sed -n 's/^ADDRESS=//p' "$lease" | head -n 1)
        printf '[INFO] DHCP IPv4 (dirección de concesión): %s\n' "${direccion_lease:-no disponible}"
        if [[ $direccion_lease =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] &&
           grep -Fxq -- "$direccion_lease" <<< "$ipv4_asignadas"; then
            lease_verificado=1
            ok "Concesión DHCP IPv4 presente y dirección asignada a $interfaz."
        else
            falta "La concesión DHCP no coincide con la IPv4 de $interfaz."
        fi
    else
        revisar "No se pudo verificar concesión DHCP real de $interfaz "
        revisar "(archivo de lease de networkd ausente o ilegible); no se certifica DHCP."
    fi
    if [[ -z $ipv4_asignadas ]]; then
        falta "No hay IPv4 asignada a $interfaz."
    else
        ok "La interfaz $interfaz tiene IPv4 asignada."
    fi
    if ip -4 route get 1.1.1.1 >/dev/null 2>&1; then
        ok "El kernel calcula una ruta IPv4 de salida."
    else
        falta "No existe ruta IPv4 utilizable para el destino de prueba."
    fi
else
    falta "No hay ruta IPv4 por defecto."
fi

seccion "DNS y /etc/resolv.conf"
if systemctl is-active --quiet systemd-resolved.service; then
    ok "systemd-resolved está activo."
else
    falta "systemd-resolved no está activo."
fi
printf '[INFO] ls -l /etc/resolv.conf:\n'
ls -l /etc/resolv.conf 2>&1 || falta "/etc/resolv.conf ausente."
destino_resolv=$(readlink -f /etc/resolv.conf 2>/dev/null || true)
printf '[INFO] readlink -f /etc/resolv.conf: %s\n' "${destino_resolv:-sin-destino}"
if [[ -L /etc/resolv.conf && $destino_resolv == /run/systemd/resolve/stub-resolv.conf ]]; then
    ok "/etc/resolv.conf enlaza al stub de systemd-resolved esperado."
else
    falta "/etc/resolv.conf no enlaza al stub esperado /run/systemd/resolve/stub-resolv.conf."
fi
printf '[INFO] Contenido efectivo de /etc/resolv.conf:\n'
cat /etc/resolv.conf 2>&1 || true
printf '\n[INFO] resolvectl status (DNS global y por interfaz):\n'
resolvectl status --no-pager 2>&1 || falta "No se pudo ejecutar resolvectl status."
printf '\n[INFO] Servidores DNS efectivos de resolved (incluido DHCP por enlace):\n'
dns_efectivo=$(resolvectl dns 2>&1)
dns_codigo=$?
printf '%s\n' "$dns_efectivo"
if [[ $dns_codigo -ne 0 ]] || ! grep -Eq '([0-9]{1,3}\.){3}[0-9]{1,3}|(^|[[:space:]])[0-9a-fA-F]*:[0-9a-fA-F:]+([[:space:]]|$)' <<< "$dns_efectivo"; then
    revisar "No se pudieron confirmar servidores DNS efectivos con resolvectl dns."
else
    ok "resolvectl muestra servidores DNS configurados (revisar origen por enlace)."
fi
# Origen DNS: el estado de resolved mezcla fuentes. Separar global,
# configuración estática del enlace y DNS confirmado en concesión DHCP.
printf '[INFO] DNS global efectivo (no equivale a DNS entregado por DHCP):\n'
printf '%s\n' "$dns_efectivo" | grep -E '^Global:' || \
    revisar "resolvectl dns no permite identificar la sección Global."
if [[ -n ${interfaz:-} ]]; then
    printf '[INFO] DNS efectivos por enlace %s:\n' "$interfaz"
    dns_enlace=$(resolvectl dns "$interfaz" 2>&1)
    dns_enlace_codigo=$?
    printf '%s\n' "$dns_enlace"
    if (( dns_enlace_codigo != 0 )); then
        revisar "No se pueden consultar los DNS efectivos del enlace $interfaz."
    fi

    # Solo para diagnóstico: networkctl indica el archivo realmente seleccionado.
    archivo_red=$(sed -n 's/^.*Network File:[[:space:]]*//p' <<< "$estado_red" | head -n 1)
    if [[ -n $archivo_red && -r $archivo_red ]]; then
        printf '[INFO] Archivo .network efectivo: %s\n' "$archivo_red"
        printf '[INFO] DNS= estáticos declarados en .network (no confundir con DHCP):\n'
        awk '
            /^[[:space:]]*\[/ { red = ($0 ~ /^[[:space:]]*\[Network\][[:space:]]*$/) }
            red && /^[[:space:]]*DNS[[:space:]]*=/ { print; encontrado = 1 }
            END { if (!encontrado) exit 1 }
        ' "$archivo_red" || printf '(sin directiva DNS= en [Network] del archivo principal)\n'
        printf '[INFO] Las directivas mostradas corresponden al archivo principal; revisa sus drop-ins.\n'
    else
        revisar "No se pudo identificar el archivo .network efectivo para distinguir DNS estático de DHCP."
    fi

    # Un lease DHCP real es la evidencia de lo que ofreció el servidor; la mera
    # presencia de un DNS en resolvectl no demuestra su procedencia.
    if [[ ${lease_verificado:-0} == 1 && -r $lease ]]; then
        dns_lease=$(sed -n 's/^DNS=//p' "$lease" | tail -n 1)
        printf '[INFO] DNS ofrecidos en concesión DHCP (%s): %s\n' \
            "$lease" "${dns_lease:-ninguno registrado}"
        if [[ -z $dns_lease ]]; then
            revisar "La concesión DHCP no registra servidores DNS; no se atribuyen al DHCP."
        elif (( dns_enlace_codigo == 0 )); then
            coincidencias=0
            faltantes=0
            normalizado=$(printf '%s' "$dns_enlace" | tr '\n\t' '  ')
            read -r -a servidores_lease <<< "$dns_lease"
            for servidor in "${servidores_lease[@]}"; do
                # Comparar tokens sin interpretar los puntos de una IP como regex.
                if [[ " $normalizado " == *" $servidor "* ]]; then
                    coincidencias=$((coincidencias + 1))
                    printf '[INFO] DNS DHCP presente en resolved por enlace: %s\n' "$servidor"
                else
                    faltantes=$((faltantes + 1))
                    printf '[INFO] DNS DHCP no encontrado entre DNS del enlace: %s\n' "$servidor"
                fi
            done
            if (( faltantes == 0 && coincidencias > 0 )); then
                ok "DNS entregados por DHCP presentes en los DNS efectivos de $interfaz."
            else
                revisar "Los DNS del lease DHCP no coinciden completamente con los DNS efectivos."
            fi
        else
            revisar "No es posible correlacionar DNS de la concesión con resolved."
        fi
    else
        revisar "No hay concesion DHCP verificada para correlacionar el DNS del enlace."
    fi
fi
printf '[INFO] Configuración global y drop-ins de resolved (si la herramienta existe):\n'
if command -v systemd-analyze >/dev/null 2>&1; then
    systemd-analyze cat-config systemd/resolved.conf 2>&1 || \
        revisar "No se puede reconstruir resolved.conf y sus drop-ins."
else
    revisar "systemd-analyze no disponible; se desconoce el origen de DNS global manual."
fi
if resolvectl query example.com >/dev/null 2>&1; then
    ok "resolvectl resuelve example.com."
else
    falta "resolvectl no resuelve example.com."
fi
if getent hosts example.com >/dev/null 2>&1; then
    ok "getent hosts example.com resuelve por NSS."
else
    falta "getent hosts example.com no resuelve por NSS."
fi
if getent hosts localhost >/dev/null 2>&1; then
    ok "getent hosts localhost resuelve."
else
    falta "getent hosts localhost no resuelve."
fi

seccion "Conectividad"
if command -v ping >/dev/null 2>&1; then
    if ping -c 3 -W 3 1.1.1.1 >/dev/null 2>&1; then
        ok "ping a 1.1.1.1 responde."
    else
        revisar "ping a 1.1.1.1 no responde; confirma si ICMP está permitido en la red."
    fi
    if ping -c 3 -W 3 example.com >/dev/null 2>&1; then
        ok "ping a example.com responde (resolución y ruta)."
    else
        revisar "ping a example.com no responde; puede ser ICMP bloqueado o DNS."
    fi
else
    revisar "ping no está instalado; usa resolvectl y una prueba TCP si corresponde."
fi

seccion "Tiempo y zona horaria"
printf '[INFO] timedatectl:\n'
timedatectl 2>&1 || falta "No se pudo ejecutar timedatectl."
printf '[INFO] Propiedades:\n'
timedatectl show -p Timezone,LocalRTC,NTPSynchronized,CanNTP --no-pager 2>&1 || true
printf '[INFO] timesync-status:\n'
timedatectl timesync-status 2>&1 || revisar "timesync-status no disponible."
printf '[INFO] /etc/localtime -> %s\n' "$(readlink -f /etc/localtime 2>/dev/null || echo ausente)"
printf '[INFO] /etc/adjtime:\n'
cat /etc/adjtime 2>&1 || revisar "/etc/adjtime ausente."
if [[ $(timedatectl show -p NTPSynchronized --value 2>/dev/null) == yes ]]; then
    ok "El reloj está sincronizado por NTP."
else
    falta "timedatectl no reporta NTPSynchronized=yes."
fi
if [[ $(timedatectl show -p Timezone --value 2>/dev/null) == America/Tegucigalpa ]]; then
    ok "Zona horaria America/Tegucigalpa."
else
    revisar "Zona horaria distinta de America/Tegucigalpa."
fi
printf '[INFO] journalctl -b -u systemd-timesyncd.service (últimas 30 líneas):\n'
journalctl -b -u systemd-timesyncd.service --no-pager -n 30 2>&1 || true

seccion "Administración y registros"
printf '[INFO] localectl status:\n'
localectl status 2>&1 || revisar "localectl no disponible."
printf '\n[INFO] loginctl list-sessions:\n'
loginctl list-sessions --no-pager 2>&1 || revisar "loginctl no disponible."
printf '\n[INFO] journalctl --disk-usage: %s\n' "$(journalctl --disk-usage 2>&1)"
printf '[INFO] /var/log/journal: '
if [[ -d /var/log/journal ]]; then
    stat -c '%U:%G %a %n' /var/log/journal 2>/dev/null || ls -ld /var/log/journal
    ok "Journal persistente presente."
else
    revisar "/var/log/journal no existe; el journal puede ser volátil."
fi
for herramienta in run0 sudo su; do
    if command -v "$herramienta" >/dev/null 2>&1; then
        printf '[INFO] Elevación disponible: %s\n' "$(command -v "$herramienta")"
        encontrada=1
    fi
done
[[ ${encontrada-} == 1 ]] || revisar "No se encontró run0, sudo ni su."
printf '[INFO] Grupo wheel: %s\n' "$(getent group wheel 2>/dev/null || echo ausente)"
printf '\n[INFO] journalctl -b -p warning (últimas 40 líneas):\n'
journalctl -b -p warning --no-pager -n 40 2>&1 || true

seccion "Resumen"
printf 'Aprobadas: %s | Fallos: %s | Pendientes: %s\n' "$aprobadas" "$fallos" "$pendientes"
printf 'Copia esta salida a un archivo externo y redacta datos sensibles antes de adjuntarla.\n'
if (( fallos > 0 )); then
    exit 2
fi
if (( pendientes > 0 )); then
    exit 3
fi
exit 0
