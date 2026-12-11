#!/usr/bin/env bash
# KRN-015 - Construcción controlada de libdrm, Wayland y Mesa (BLFS 13.1).
# Se ejecuta como root dentro del chroot de ONYX OS / LFS 13.1-systemd.
set -euo pipefail
export LC_ALL=C
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

INCIDENCIA=KRN-015
BASE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
VERSIONES=${VERSIONES:-$BASE/versiones-graficos.conf}
SUMAS=${SUMAS:-$BASE/fuentes-graficos.sha256}
SOURCES=${SOURCES:-/sources}
LOG_FILE=${LOG_FILE:-$SOURCES/krn-015-construccion.log}
JOBS=${JOBS:-2}
PERMITIR_SIN_SUMA=0
DRY_RUN=0
REGISTRAR_SUMAS=0

error() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }
info() { printf '[INFO] %s\n' "$*"; }
ok() { printf '[OK] %s\n' "$*"; }
seccion() { printf '\n=== %s ===\n' "$*"; }

uso() {
    cat <<'FIN'
Uso: construir-mesa.sh [opciones]

  --sources DIR              Fuentes verificadas (por defecto /sources).
  --log ARCHIVO              Registro de la construcción.
  --jobs N                   Trabajos paralelos de ninja/make (por defecto 2).
  --versiones ARCHIVO        Archivo de versiones (por defecto versiones-graficos.conf).
  --sumas ARCHIVO            Archivo de sumas SHA-256 (por defecto fuentes-graficos.sha256).
  --registrar-sumas          Imprime las sumas de los tarballs y no construye.
  --permitir-fuentes-sin-suma  Permite continuar sin suma registrada (solo laboratorio).
  --dry-run                  Comprueba entorno, fuentes y órdenes sin compilar.
  -h, --help                 Muestra esta ayuda.
FIN
}

while [[ $# -gt 0 ]]; do
    case $1 in
        --sources) SOURCES=${2-}; shift 2 ;;
        --log) LOG_FILE=${2-}; shift 2 ;;
        --jobs) JOBS=${2-}; shift 2 ;;
        --versiones) VERSIONES=${2-}; shift 2 ;;
        --sumas) SUMAS=${2-}; shift 2 ;;
        --registrar-sumas) REGISTRAR_SUMAS=1; shift ;;
        --permitir-fuentes-sin-suma) PERMITIR_SIN_SUMA=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) uso; exit 0 ;;
        *) error "Opción desconocida: $1. Usa --help." ;;
    esac
done

[[ $SOURCES == /* ]] || error "Indica una ruta absoluta para --sources."
[[ $LOG_FILE == /* ]] || error "Indica una ruta absoluta para --log."
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || error "El número de trabajos debe ser un entero positivo."
[[ -f $VERSIONES ]] || error "Falta el archivo de versiones: $VERSIONES."
[[ -f $SUMAS ]] || error "Falta el archivo de sumas: $SUMAS."
# shellcheck source=/dev/null
source "$VERSIONES"

for variable in LIBDRM_VERSION WAYLAND_VERSION WAYLAND_PROTOCOLS_VERSION \
    LIBEVDEV_VERSION MTDEV_VERSION LIBINPUT_VERSION MESA_VERSION; do
    [[ -n ${!variable-} ]] || error "Falta $variable en $VERSIONES."
done

tarball() { printf '%s-%s.tar.xz' "$1" "$2"; }

LIBDRM=$(tarball libdrm "$LIBDRM_VERSION")
WAYLAND=$(tarball wayland "$WAYLAND_VERSION")
WAYLAND_PROTOCOLS=$(tarball wayland-protocols "$WAYLAND_PROTOCOLS_VERSION")
LIBEVDEV=$(tarball libevdev "$LIBEVDEV_VERSION")
MTDEV=$(tarball mtdev "$MTDEV_VERSION")
LIBINPUT=$(tarball libinput "$LIBINPUT_VERSION")
MESA=$(tarball mesa "$MESA_VERSION")

PAQUETES=("$LIBDRM" "$WAYLAND" "$WAYLAND_PROTOCOLS" "$LIBEVDEV" "$MTDEV" "$LIBINPUT" "$MESA")

seccion "Entorno"
printf 'Incidencia: %s\n' "$INCIDENCIA"
printf 'Fuentes: %s\n' "$SOURCES"
printf 'Registro: %s\n' "$LOG_FILE"
printf 'Trabajos: %s\n' "$JOBS"
printf 'Versiones: libdrm %s, wayland %s, wayland-protocols %s, libevdev %s, mtdev %s, libinput %s, mesa %s\n' \
    "$LIBDRM_VERSION" "$WAYLAND_VERSION" "$WAYLAND_PROTOCOLS_VERSION" \
    "$LIBEVDEV_VERSION" "$MTDEV_VERSION" "$LIBINPUT_VERSION" "$MESA_VERSION"

for herramienta in meson ninja pkg-config tar sha256sum make gcc ldconfig; do
    if [[ $REGISTRAR_SUMAS == 1 ]]; then
        [[ $herramienta == sha256sum ]] || continue
    fi
    command -v "$herramienta" >/dev/null 2>&1 ||
        error "Falta $herramienta; instala las herramientas BLFS antes de continuar."
done
ok "Herramientas de construcción presentes."

if [[ $DRY_RUN == 0 && $REGISTRAR_SUMAS == 0 ]]; then
    [[ $EUID == 0 ]] || error "Ejecuta como root dentro del chroot de ONYX OS."
    [[ -f /etc/os-release ]] || error "Falta /etc/os-release."
    grep -qi 'Linux From Scratch' /etc/os-release ||
        error "Este entorno no se identifica como Linux From Scratch."
    if [[ -d /proc/1/root ]]; then
        raiz_actual=$(stat -c '%d:%i' / 2>/dev/null || true)
        raiz_pid1=$(stat -c '%d:%i' /proc/1/root 2>/dev/null || true)
        [[ -n $raiz_actual && $raiz_actual != "$raiz_pid1" ]] ||
            error "No se pudo confirmar el aislamiento del chroot."
    fi
    ok "Entorno LFS y chroot confirmados."
fi

comprobar_fuente() {
    local archivo=$1 ruta=$SOURCES/$1 suma esperada
    [[ -f $ruta ]] || error "Falta la fuente $ruta."
    if [[ $REGISTRAR_SUMAS == 1 ]]; then
        suma=$(sha256sum "$ruta" | awk '{print $1}')
        printf '%s  %s\n' "$suma" "$archivo"
        return 0
    fi
    esperada=$(awk -v f="$archivo" '$2==f {print $1; exit}' "$SUMAS")
    if [[ -z $esperada ]]; then
        if [[ $PERMITIR_SIN_SUMA == 1 ]]; then
            info "Sin suma registrada para $archivo; se continúa por opción explícita."
            return 0
        fi
        error "No hay suma SHA-256 para $archivo en $SUMAS. Añádela desde BLFS 13.1."
    fi
    suma=$(sha256sum "$ruta" | awk '{print $1}')
    [[ $suma == "$esperada" ]] ||
        error "La suma SHA-256 de $archivo no coincide (esperada $esperada, obtenida $suma)."
    ok "Fuente verificada: $archivo"
}

seccion "Fuentes"
for paquete in "${PAQUETES[@]}"; do
    comprobar_fuente "$paquete"
done
if [[ $REGISTRAR_SUMAS == 1 ]]; then
    info "Copia las líneas anteriores en $SUMAS solo tras contrastarlas con BLFS."
    exit 0
fi
[[ $DRY_RUN == 1 ]] || mkdir -p "$(dirname -- "$LOG_FILE")"

CONSTRUCCION=$SOURCES/krn-015-construccion
[[ $DRY_RUN == 1 ]] || {
    rm -rf -- "$CONSTRUCCION"
    mkdir -p -- "$CONSTRUCCION"
}

registrar() {
    [[ $DRY_RUN == 1 ]] && return 0
    printf '%s\n' "$*" >>"$LOG_FILE"
}

ejecutar() {
    printf '+ %s\n' "$*"
    registrar "+ $*"
    if [[ $DRY_RUN == 0 ]]; then
        "$@" >>"$LOG_FILE" 2>&1
    fi
}

extraer() {
    local paquete=$1 directorio
    if [[ $DRY_RUN == 1 ]]; then
        printf '%s\n' "$CONSTRUCCION/${paquete%.tar.xz}"
        return 0
    fi
    rm -rf -- "$CONSTRUCCION/${paquete%.tar.xz}"
    tar -xf "$SOURCES/$paquete" -C "$CONSTRUCCION"
    directorio=$(find "$CONSTRUCCION" -maxdepth 1 -mindepth 1 -type d \
        -name "${paquete%.tar.xz}" -print -quit)
    [[ -n $directorio ]] || error "No se pudo extraer $paquete."
    printf '%s\n' "$directorio"
}

meson_instalar() {
    local paquete=$1; shift
    local directorio
    directorio=$(extraer "$paquete")
    seccion "$paquete"
    ejecutar meson setup "$directorio/build" "$directorio" \
        --prefix=/usr --buildtype=release "$@"
    ejecutar ninja -C "$directorio/build" -j "$JOBS"
    ejecutar ninja -C "$directorio/build" install
}

seccion "Orden de construcción"
printf '%s\n' "1. libdrm" "2. wayland" "3. wayland-protocols" "4. libevdev" \
    "5. mtdev" "6. libinput" "7. Mesa"

meson_instalar "$LIBDRM" -Dudev=true -Dtests=false -Dman-pages=disabled \
    -Dvalgrind=disabled
meson_instalar "$WAYLAND" -Ddocumentation=false -Dtests=false
meson_instalar "$WAYLAND_PROTOCOLS" -Dtests=false
meson_instalar "$LIBEVDEV" -Ddocumentation=false -Dtests=disabled

seccion "$MTDEV"
MTDEV_DIR=$(extraer "$MTDEV")
(
    cd -- "$MTDEV_DIR"
    ejecutar ./configure --prefix=/usr --disable-static
    ejecutar make -j "$JOBS"
    ejecutar make install
)

meson_instalar "$LIBINPUT" -Ddocumentation=false -Dtests=false \
    -Ddebug-gui=false -Dlibwacom=false

MESA_PLATAFORMAS=${MESA_PLATAFORMAS:-x11,wayland}
MESA_GALLIUM_DRIVERS=${MESA_GALLIUM_DRIVERS:-iris,i915,radeonsi,nouveau,virgl,swrast}
MESA_VULKAN_DRIVERS=${MESA_VULKAN_DRIVERS:-intel}
meson_instalar "$MESA" \
    -Dplatforms="$MESA_PLATAFORMAS" \
    -Dglx=dri \
    -Degl=enabled \
    -Dgles2=enabled \
    -Dgbm=enabled \
    -Dgallium-drivers="$MESA_GALLIUM_DRIVERS" \
    -Dvulkan-drivers="$MESA_VULKAN_DRIVERS" \
    -Dllvm=enabled \
    -Dvalgrind=disabled \
    -Dtests=false

seccion "Bibliotecas instaladas"
faltan=0
for biblioteca in libdrm.so.2 libEGL.so.1 libGLESv2.so.2 libgbm.so.1 \
    libinput.so.10 libevdev.so.2; do
    encontrada=$(find /usr/lib /usr/lib64 -maxdepth 1 -name "$biblioteca" \
        -print -quit 2>/dev/null || true)
    if [[ -n $encontrada ]]; then
        ok "$encontrada"
    else
        printf '[FALTA] %s\n' "$biblioteca" >&2
        faltan=$((faltan + 1))
    fi
done

if [[ $DRY_RUN == 0 ]]; then
    ejecutar ldconfig
fi

seccion "Resumen"
if (( faltan > 0 )); then
    error "Faltan $faltan bibliotecas; revisa $LOG_FILE."
fi
ok "Mesa y dependencias instalados. Ejecuta diagnostico-graficos.sh sobre la raíz."
printf 'Registro: %s\n' "$LOG_FILE"
