#!/usr/bin/env bash
set -uo pipefail
export LC_ALL=C
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }
ok() { printf '[OK] %s\n' "$*"; }
falta() { printf '[FALTA] %s\n' "$*"; faltantes=$((faltantes + 1)); }
revisar() { printf '[REVISAR] %s\n' "$*"; pendientes=$((pendientes + 1)); }

if [[ $# == 3 ]]; then
    base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 1
    exec /bin/bash "$base/configurar-lfs.sh" --diagnose --root "$1" --device "$2" --uuid "$3"
fi
[[ $# == 1 ]] || error "Uso: bash $0 /ruta/absoluta/lfs [dispositivo UUID]"
[[ $1 == /* ]] || error "Indica una ruta absoluta."
for comando in realpath findmnt lsblk readlink stat awk; do
    command -v "$comando" >/dev/null || error "Falta en Ubuntu Live: $comando"
done
raiz=$(realpath -e -- "$1") || error "No se pudo resolver la ruta."
[[ $raiz != / && -d $raiz ]] || error "La ruta debe ser distinta de / y ser un directorio."
montajes=$(findmnt -lnR -o VFS-OPTIONS --mountpoint "$raiz") ||
    error "La ruta debe ser un punto de montaje exacto."
[[ -n $montajes ]] || error "No se pudo verificar el montaje."
while IFS= read -r opciones; do
    [[ ,$opciones, == *,ro,* ]] || error "La raíz y sus submontajes deben estar en modo ro."
done <<< "$montajes"

faltantes=0
pendientes=0

# Resuelve los enlaces absolutos desde la raíz LFS y acota los relativos a ella.
# Solo usa los binarios del anfitrión. Devuelve vacío si la ruta queda incompleta.
resolver() {
    local resto=${1#/} actual=$raiz pieza destino candidato saltos=0
    while [[ -n $resto ]]; do
        pieza=${resto%%/*}
        if [[ $resto == */* ]]; then resto=${resto#*/}; else resto=; fi
        case $pieza in
            ''|.) continue ;;
            ..)
                [[ $actual == "$raiz" ]] || actual=${actual%/*}
                continue ;;
        esac
        candidato=$actual/$pieza
        if [[ -L $candidato ]]; then
            (( ++saltos <= 40 )) || return 1
            destino=$(readlink -- "$candidato") || return 1
            if [[ $destino == /* ]]; then actual=$raiz; fi
            resto=${destino#/}${resto:+/$resto}
        else
            [[ -e $candidato ]] || return 1
            [[ -z $resto || -d $candidato ]] || return 1
            actual=$candidato
        fi
    done
    printf '%s\n' "$actual"
}

ejecutable() {
    local ruta
    ruta=$(resolver "$1") && [[ -f $ruta && -x $ruta ]] || return 1
    printf '%s\n' "$ruta"
}

# Para datos de /etc, solo se abren archivos regulares legibles.
configuracion() {
    local ruta
    archivo=
    if ! ruta=$(resolver "$1"); then
        falta "$1 ausente o con ruta sin resolver."
    elif [[ ! -f $ruta || ! -r $ruta ]]; then
        revisar "$1 no es un archivo regular legible. Comprueba permisos y tipo."
    else
        archivo=$ruta
        return 0
    fi
    return 1
}

base_publica() {
    local etc ruta
    archivo=
    if ! etc=$(resolver /etc); then
        falta "$1 ausente o con ruta sin resolver."
        return 1
    fi
    ruta=$etc/${1##*/}
    if [[ -L $ruta ]] || { [[ -f $ruta ]] && [[ $(stat -c '%h' -- "$ruta") != 1 ]]; }; then
        revisar "$1 tiene enlaces. Se omite su lectura."
        return 1
    fi
    configuracion "$1"
}

metadatos_autenticacion() {
    local nombre=$1 etc ruta datos propietario grupo_propietario modo resto
    if ! etc=$(resolver /etc) || [[ ! -e $etc/$nombre && ! -L $etc/$nombre ]]; then
        case $nombre in
            shadow|gshadow) falta "/etc/$nombre ausente." ;;
            *) printf '[INFO] Respaldo /etc/%s ausente.\n' "$nombre" ;;
        esac
        return 1
    fi
    ruta=$etc/$nombre
    if [[ -L $ruta || ! -f $ruta ]]; then
        revisar "/etc/$nombre no es un archivo regular directo. Se omite su inspección."
        return 1
    fi
    if ! datos=$(stat -c '%u %g %a | mtime=%y | ctime=%z' -- "$ruta"); then
        revisar "No se pudieron consultar los metadatos de /etc/$nombre."
        return 1
    fi
    read -r propietario grupo_propietario modo resto <<< "$datos"
    printf '[INFO] /etc/%s | UID=%s GID=%s modo=%s %s\n' \
        "$nombre" "$propietario" "$grupo_propietario" "$modo" "$resto"
    if [[ $propietario != 0 || ! $modo =~ ^(0|400|600|640)$ ]] ||
        [[ $modo == 640 && $grupo_propietario != 0 ]]; then
        revisar "Propietario, grupo o permisos de /etc/$nombre requieren revisión."
    fi
    if [[ ! -s $ruta ]]; then
        revisar "/etc/$nombre está vacío."
        return 1
    fi
}

clasificar_autenticacion() {
    local archivo_publico=$1 nombre=$2 protegida=$3 utilizable=$4 campos=$5 estado
    [[ -n $archivo_publico ]] || return 0
    printf '\n/etc/%s\n' "$nombre"
    awk -F: -v campos="$campos" -v utilizable="$utilizable" '
        NF != campos || $1 !~ /^[a-zA-Z0-9_.-]+\$?$/ {
            printf "[INFO] Línea %d omitida por estructura o nombre inválido.\n", FNR
            mal=1
            next
        }
        {
            if ($2 == "x") {
                clase="marcador x"
                if (!utilizable) referencias=1
            } else if ($2 ~ /^[!*]/) {
                clase="bloqueado"
                if (utilizable || $2 !~ /^(!|!!|\*)$/) mal=1
            } else if ($2 == "") {
                clase="vacío"
                if (campos == 7 || utilizable) mal=1
            } else {
                clase="otro"
                mal=1
            }
            printf "[INFO] %s | %s\n", $1, clase
        }
        END { if (mal || referencias) exit 3 }
    ' "$archivo_publico"
    estado=$?
    case $estado in
        0) ;;
        3)
            if [[ $utilizable == 0 ]]; then
                revisar "/etc/$nombre tiene campos que requieren revisión. /etc/$protegida falta, está vacío o no pudo inspeccionarse."
            else
                revisar "/etc/$nombre tiene campos que requieren revisión."
            fi ;;
        *) revisar "No se pudo completar la clasificación de /etc/$nombre." ;;
    esac
}

printf '=== KRN-010 | %s ===\n' "$raiz"
ok "Montaje exacto y submontajes en modo ro."
if ! findmnt -lnR -o TARGET,SOURCE,FSTYPE,UUID,VFS-OPTIONS --mountpoint "$raiz"; then
    revisar "No se pudo obtener el origen de los montajes."
fi
if ! lsblk -o NAME,TYPE,SIZE,FSTYPE,UUID,PARTUUID,MOUNTPOINTS; then
    revisar "No se pudo listar los dispositivos de Ubuntu Live."
fi

printf '\n=== systemd e init ===\n'
systemd=$(ejecutable /usr/lib/systemd/systemd) || systemd=
init=$(ejecutable /sbin/init) || init=
[[ -n $systemd ]] && ok "Binario ejecutable de systemd presente." ||
    falta "Binario ejecutable /usr/lib/systemd/systemd."
if [[ -z $init ]]; then
    falta "/sbin/init ausente, no ejecutable o con enlace roto."
elif [[ -n $systemd && $init -ef $systemd ]]; then
    ok "/sbin/init apunta al binario de systemd de LFS."
else
    revisar "/sbin/init existe, pero no se pudo identificar como el binario de systemd."
fi
for herramienta in systemctl udevadm; do
    ejecutable "/usr/bin/$herramienta" >/dev/null && ok "$herramienta presente." ||
        falta "$herramienta ejecutable."
done
for unidad in default.target multi-user.target systemd-journald.service systemd-udevd.service getty@.service; do
    encontrada=
    for base in /etc/systemd/system /usr/local/lib/systemd/system /usr/lib/systemd/system /lib/systemd/system; do
        padre=$(resolver "$base") || continue
        if [[ -e $padre/$unidad || -L $padre/$unidad ]]; then
            encontrada=$base/$unidad
            break
        fi
    done
    if [[ -z $encontrada ]]; then
        falta "Unidad $unidad en las rutas persistentes."
    elif destino=$(resolver "$encontrada") && [[ -f $destino && -s $destino ]]; then
        ok "Archivo de unidad $encontrada presente."
    else
        revisar "$encontrada está vacía, enmascarada o tiene un enlace sin resolver."
    fi
done
revisar "Para auditar versión, dependencias de consola y estado de cuentas, ejecuta este script con raíz, dispositivo y UUID."
revisar "Confirmar objetivo, unidades, dependencias y systemd como PID 1 tras arrancar LFS."

printf '\n=== Cuentas y grupos ===\n'
if base_publica /etc/passwd; then
    passwd=$archivo
    if awk -F: 'NF != 7 || $1 == "" || $3 !~ /^[0-9]+$/ || $4 !~ /^[0-9]+$/ || nombres[$1]++ { mal=1 }
        $1 == "root" && $3 == 0 { root=1 } END { exit (mal || !root) }' "$passwd"; then
        ok "/etc/passwd tiene campos válidos y root con UID 0."
    else
        revisar "Estructura de /etc/passwd o cuenta root."
    fi
    if awk -F: '$3 ~ /^[0-9]+$/ && $3 >= 1000 && $3 < 65534 &&
        $7 ~ /^\// && $7 !~ /\/(false|nologin)$/ { usuario=1 } END { exit !usuario }' "$passwd"; then
        ok "Hay al menos una cuenta en el rango habitual con shell de sesión."
    else
        revisar "Identificar la cuenta local prevista para KRN-010."
    fi
else
    passwd=
fi
grupo=
if base_publica /etc/group; then
    grupo=$archivo
    if awk -F: 'NF != 4 || $1 == "" || $3 !~ /^[0-9]+$/ || nombres[$1]++ { mal=1 }
        $1 == "root" && $3 == 0 { root=1 } END { exit (mal || !root) }' "$grupo"; then
        ok "/etc/group tiene campos válidos y grupo root con GID 0."
    else
        revisar "Estructura de /etc/group o grupo root."
    fi
    if [[ -n $passwd ]]; then
        if awk -F: 'FILENAME == ARGV[1] { grupos[$3+0]=1; next }
            !(($4+0) in grupos) { mal=1 } END { exit mal }' "$grupo" "$passwd"; then
            ok "Los GID primarios de las cuentas existen en /etc/group."
        else
            revisar "Hay cuentas con GID primario ausente en /etc/group."
        fi
    fi
fi
printf '\n=== Inspección de autenticación ===\n'
shadow_disponible=0
gshadow_disponible=0
if metadatos_autenticacion shadow; then shadow_disponible=1; fi
if metadatos_autenticacion gshadow; then gshadow_disponible=1; fi
for nombre in shadow gshadow; do
    for sufijo in - .bak .old .orig; do
        metadatos_autenticacion "$nombre$sufijo" || continue
    done
done
clasificar_autenticacion "$passwd" passwd shadow "$shadow_disponible" 7
clasificar_autenticacion "$grupo" group gshadow "$gshadow_disponible" 4
for herramienta in useradd usermod groupadd pwconv grpconv pwck grpck vipw vigr passwd; do
    if ejecutable "/usr/sbin/$herramienta" >/dev/null ||
        ejecutable "/usr/bin/$herramienta" >/dev/null; then
        ok "$herramienta presente."
    else
        falta "$herramienta ejecutable."
    fi
done
if archivo_login=$(resolver /etc/login.defs) && [[ -f $archivo_login ]]; then
    ok "/etc/login.defs presente."
else
    falta "/etc/login.defs ausente o no es un archivo regular."
fi
revisar "Confirmar la correspondencia de cuentas y grupos con las bases protegidas. Solo se inspeccionaron sus metadatos."
revisar "Confirmar el inicio de sesión de la cuenta prevista tras arrancar."

printf '\n=== fstab ===\n'
if configuracion /etc/fstab; then
    if awk '/^[[:space:]]*(#|$)/ { next }
        NF < 4 || NF > 6 || (NF >= 5 && $5 !~ /^[0-9]+$/) ||
        (NF == 6 && $6 !~ /^[0-9]+$/) { mal=1 }
        END { exit mal }' "$archivo"; then
        ok "Estructura básica de /etc/fstab."
    else
        revisar "Formato de una o más entradas de /etc/fstab."
    fi
    entradas=$(awk '$1 !~ /^#/ && $2 == "/" { print $1, $3 }' "$archivo")
    if [[ -z $entradas ]]; then
        falta "Entrada para / en /etc/fstab."
    elif [[ $entradas == *$'\n'* ]]; then
        revisar "Hay varias entradas para / en /etc/fstab."
    else
        read -r origen tipo <<< "$entradas"
        uuid=$(findmnt -n -o UUID --mountpoint "$raiz") || uuid=
        tipo_montado=$(findmnt -n -o FSTYPE --mountpoint "$raiz") || tipo_montado=
        if [[ -n $uuid && $origen == "UUID=$uuid" && $tipo == "$tipo_montado" ]]; then
            ok "UUID y tipo de / coinciden con el montaje inspeccionado."
        else
            revisar "Comparar el origen y tipo de / en fstab con el inventario de la VM."
        fi
    fi
    revisar "Contrastar las entradas adicionales, swap y opciones de fstab con el esquema de arranque."
fi

printf '\n=== Hostname, resolución local y locale ===\n'
hostname=
if configuracion /etc/hostname; then
    hostname=$(awk 'NF && $1 !~ /^#/ { print $0 }' "$archivo")
    if [[ $hostname =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?$ ]]; then
        ok "/etc/hostname contiene un nombre simple con formato válido."
    else
        revisar "/etc/hostname vacío o con formato distinto del nombre simple esperado."
        hostname=
    fi
fi
if configuracion /etc/hosts; then
    if awk '$1 == "127.0.0.1" || $1 == "::1" {
        for (i=2; i<=NF && $i !~ /^#/; i++) if ($i == "localhost") encontrado=1
        } END { exit !encontrado }' "$archivo"; then
        ok "/etc/hosts asocia localhost con una dirección de bucle local."
    else
        revisar "Asociación local de localhost en /etc/hosts."
    fi
    if [[ -n $hostname ]]; then
        if awk -v nombre="$hostname" '$1 !~ /^#/ && NF > 1 {
            for (i=2; i<=NF && $i !~ /^#/; i++)
                if (tolower($i) == tolower(nombre)) encontrado=1
            } END { exit !encontrado }' "$archivo"; then
            ok "El hostname figura como nombre en /etc/hosts."
        else
            revisar "El hostname no figura en /etc/hosts. Confirmar el mecanismo de resolución local."
        fi
    fi
fi
if configuracion /etc/nsswitch.conf; then
    if awk '$1 == "hosts:" { for (i=2; i<=NF && $i !~ /^#/; i++) if ($i == "files") presente=1 }
        END { exit !presente }' "$archivo"; then
        ok "La regla hosts de NSS incluye files."
    else
        revisar "La regla hosts de NSS no incluye files. Confirmar cómo se resuelven los nombres."
    fi
fi
if configuracion /etc/locale.conf; then
    if awk '/^[[:space:]]*LANG=/ {
        total++
        valor=$0
        sub(/^[[:space:]]*LANG=/, "", valor)
        if (valor ~ /^"[A-Za-z0-9_.@-]+"$/ || valor ~ /^\047[A-Za-z0-9_.@-]+\047$/)
            valor=substr(valor, 2, length(valor)-2)
        if (tolower(valor) ~ /^[a-z0-9_]+\.utf-?8(@[a-z0-9_-]+)?$/) utf8++
        } END { exit !(total == 1 && utf8 == 1) }' "$archivo"; then
        ok "/etc/locale.conf declara un LANG UTF-8."
    else
        revisar "LANG ausente, duplicado o sin un valor UTF-8 reconocible en /etc/locale.conf."
    fi
fi
if archivo_locale=$(resolver /usr/lib/locale/locale-archive) &&
    [[ -f $archivo_locale && -s $archivo_locale ]]; then
    ok "Archivo de locales de glibc presente."
else
    revisar "Comprobar si el locale está disponible en directorios individuales o integrado en glibc."
fi
revisar "Confirmar locale generado y efectivo, hostname y resolución mediante NSS en LFS arrancado."

printf '\nResumen: %s faltantes, %s puntos por revisar. Se completó la inspección estática.\n' \
    "$faltantes" "$pendientes"
exit 0
