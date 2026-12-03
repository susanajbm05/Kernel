#!/bin/bash
set -Eeuo pipefail

# ==================================================
# KRN-011 - CONFIGURACIÓN GENERAL
# ==================================================

KERNEL_VERSION="${KERNEL_VERSION:-7.1.8}"
JOBS="${JOBS:-2}"

# Rutas configurables.
SOURCE_ROOT="${SOURCE_ROOT:-/sources}"
KERNEL_DIR="${KERNEL_DIR:-$SOURCE_ROOT/linux-$KERNEL_VERSION}"
CONFIG_FILE="${CONFIG_FILE:-$SOURCE_ROOT/kernel-$KERNEL_VERSION.config}"

# Raíz donde se instalarán kernel y módulos.
# Dentro del chroot LFS normalmente debe ser "/".
TARGET_ROOT="${TARGET_ROOT:-/}"

LOG_FILE="${LOG_FILE:-$SOURCE_ROOT/krn-011-compilacion.log}"

error() {
    echo "[ERROR] $*" >&2
    exit 1
}

# ==================================================
# VALIDACIÓN DE VARIABLES
# ==================================================

if [[ "$SOURCE_ROOT" != /* ]]; then
    error "SOURCE_ROOT debe ser una ruta absoluta."
fi

if [[ "$KERNEL_DIR" != /* ]]; then
    error "KERNEL_DIR debe ser una ruta absoluta."
fi

if [[ "$CONFIG_FILE" != /* ]]; then
    error "CONFIG_FILE debe ser una ruta absoluta."
fi

if [[ "$TARGET_ROOT" != /* ]]; then
    error "TARGET_ROOT debe ser una ruta absoluta."
fi

if [[ "$TARGET_ROOT" == "/" ]]; then
    BOOT_DIR="/boot"
    MODULE_DIR="/lib/modules/$KERNEL_VERSION"

    # Vacío significa instalar directamente en /lib/modules.
    INSTALL_MOD_PATH=""
else
    TARGET_ROOT="${TARGET_ROOT%/}"
    BOOT_DIR="$TARGET_ROOT/boot"
    MODULE_DIR="$TARGET_ROOT/lib/modules/$KERNEL_VERSION"
    INSTALL_MOD_PATH="$TARGET_ROOT"
fi

# ==================================================
# PROTECCIÓN DEL ENTORNO
# ==================================================

if [[ "$EUID" -ne 0 ]]; then
    error "Ejecuta este script como root dentro del chroot LFS."
fi

for herramienta in \
    grep \
    stat \
    gcc \
    make \
    find \
    tee \
    mkdir \
    cp \
    readlink
do
    command -v "$herramienta" >/dev/null 2>&1 ||
        error "Falta la herramienta requerida: $herramienta"
done

if [[ ! -f /etc/os-release ]]; then
    error "No existe /etc/os-release; no se puede verificar el sistema."
fi

if ! grep -qx 'NAME="Linux From Scratch"' /etc/os-release; then
    echo "[ERROR] El sistema actual no fue identificado como Linux From Scratch."
    echo
    echo "Sistema detectado:"
    cat /etc/os-release
    echo
    error "Se cancela para evitar modificar el Ubuntu anfitrión."
fi

# ==================================================
# VERIFICACIÓN EXPLÍCITA DEL CHROOT
# ==================================================

if [[ ! -e /proc/1/root ]]; then
    error "No existe /proc/1/root. Verifica que /proc esté montado dentro del chroot."
fi

ROOT_ID="$(stat -Lc '%d:%i' /)"
PID1_ROOT_ID="$(stat -Lc '%d:%i' /proc/1/root)"

if [[ "$ROOT_ID" == "$PID1_ROOT_ID" ]]; then
    echo "[ERROR] No se detectó aislamiento mediante chroot."
    echo "[ERROR] La raíz actual coincide con la raíz del PID 1."
    echo "[ERROR] Este script no continuará para proteger el sistema anfitrión."
    exit 1
fi

echo "[OK] Entorno Linux From Scratch detectado."
echo "[OK] Ejecución dentro de chroot verificada."

# ==================================================
# VALIDACIÓN DEL DESTINO
# ==================================================

if [[ "$TARGET_ROOT" != "/" ]]; then
    if [[ ! -f "$TARGET_ROOT/etc/os-release" ]]; then
        error "TARGET_ROOT no contiene etc/os-release: $TARGET_ROOT"
    fi

    if ! grep -qx 'NAME="Linux From Scratch"' \
        "$TARGET_ROOT/etc/os-release"; then

        error "TARGET_ROOT no corresponde a un sistema Linux From Scratch."
    fi
fi

# ==================================================
# VALIDACIÓN DE FUENTES Y CONFIGURACIÓN
# ==================================================

if [[ ! -d "$SOURCE_ROOT" ]]; then
    error "No existe el directorio de fuentes: $SOURCE_ROOT"
fi

if [[ ! -d "$KERNEL_DIR" ]]; then
    error "No existe el árbol de fuentes del kernel: $KERNEL_DIR"
fi

if [[ ! -f "$CONFIG_FILE" ]]; then
    error "No existe la configuración versionada: $CONFIG_FILE"
fi

if [[ ! -f "$KERNEL_DIR/Makefile" ]]; then
    error "El directorio indicado no parece un árbol válido del kernel: $KERNEL_DIR"
fi

mkdir -p "$BOOT_DIR"
mkdir -p "$(dirname "$LOG_FILE")"

# ==================================================
# EVIDENCIA COMPLETA DE LA EJECUCIÓN
# ==================================================

exec > >(tee "$LOG_FILE") 2>&1

echo "=================================================="
echo " KRN-011 - Configuración y compilación Kernel Linux"
echo "=================================================="
echo
echo "Kernel:            $KERNEL_VERSION"
echo "JOBS:              $JOBS"
echo "SOURCE_ROOT:       $SOURCE_ROOT"
echo "KERNEL_DIR:        $KERNEL_DIR"
echo "CONFIG_FILE:       $CONFIG_FILE"
echo "TARGET_ROOT:       $TARGET_ROOT"
echo "BOOT_DIR:          $BOOT_DIR"
echo "MODULE_DIR:        $MODULE_DIR"
echo "LOG_FILE:          $LOG_FILE"
echo

# ==================================================
# IDENTIFICACIÓN DEL ENTORNO
# ==================================================

echo "===== ENTORNO DE COMPILACIÓN ====="

echo "Sistema detectado:"
cat /etc/os-release

echo
echo "Raíz efectiva del proceso:"
readlink -f /proc/$$/root

echo
echo "Identificador de la raíz del proceso:"
stat -Lc '%d:%i' /

echo
echo "Identificador de la raíz del PID 1:"
stat -Lc '%d:%i' /proc/1/root

echo
echo "PID del proceso:"
echo "$$"

echo
echo "Directorio actual antes de compilar:"
pwd -P

echo
echo "[OK] Linux From Scratch detectado."
echo "[OK] Chroot confirmado: la raíz del proceso difiere de la raíz del PID 1."

# ==================================================
# VERSIONES DE HERRAMIENTAS
# ==================================================

echo
echo "===== GCC ====="
gcc --version

echo
echo "===== GNU MAKE ====="
make --version

# ==================================================
# CONFIGURACIÓN VERSIONADA
# ==================================================

cd "$KERNEL_DIR"

echo
echo "===== LIMPIEZA DEL ÁRBOL DE COMPILACIÓN ====="
echo "Comando:"
echo "make clean"

make clean

echo "[OK] Árbol de compilación limpiado."

echo
echo "===== CONFIGURACIÓN VERSIONADA ====="

echo "Árbol del kernel:"
pwd -P

echo
echo "Configuración utilizada:"
echo "$CONFIG_FILE"

cp -v "$CONFIG_FILE" .config

make olddefconfig

echo "[OK] Configuración versionada aplicada."

# ==================================================
# CONFIGURACIÓN DRM / VIDEO VIRTUAL
# ==================================================

echo
echo "===== CONFIGURACIÓN DRM / VIRTUALBOX ====="

if [[ ! -x ./scripts/config ]]; then
    error "No existe o no es ejecutable ./scripts/config"
fi

./scripts/config --enable DRM
./scripts/config --enable DRM_VMWGFX
./scripts/config --enable DRM_SIMPLEDRM
./scripts/config --enable DRM_FBDEV_EMULATION
./scripts/config --enable FRAMEBUFFER_CONSOLE

make olddefconfig

echo
echo "Opciones DRM resultantes:"

grep -E \
    '^CONFIG_(DRM|DRM_VMWGFX|DRM_SIMPLEDRM|DRM_FBDEV_EMULATION|FRAMEBUFFER_CONSOLE)=' \
    .config || true

echo
echo "[OK] Configuración DRM aplicada."

# ==================================================
# COMPILACIÓN DEL KERNEL
# ==================================================

echo
echo "===== COMPILACIÓN COMPLETA DEL KERNEL ====="

echo "Comando:"
echo "make -j$JOBS"

make -j"$JOBS"

if [[ ! -f arch/x86/boot/bzImage ]]; then
    error "No se generó arch/x86/boot/bzImage"
fi

echo
echo "[OK] bzImage generado correctamente."

ls -lh arch/x86/boot/bzImage

# ==================================================
# INSTALACIÓN DE MÓDULOS
# ==================================================

echo
echo "===== INSTALACIÓN DE MÓDULOS ====="

if [[ -n "$INSTALL_MOD_PATH" ]]; then
    echo "Comando:"
    echo "make INSTALL_MOD_PATH=$INSTALL_MOD_PATH modules_install"

    make INSTALL_MOD_PATH="$INSTALL_MOD_PATH" modules_install
else
    echo "Comando:"
    echo "make modules_install"

    make modules_install
fi

if [[ ! -d "$MODULE_DIR" ]]; then
    error "No se generó el directorio de módulos: $MODULE_DIR"
fi

KO_COUNT="$(
    find "$MODULE_DIR" -type f -name '*.ko' | wc -l
)"

if [[ "$KO_COUNT" -eq 0 ]]; then
    error "No se encontraron módulos .ko en $MODULE_DIR"
fi

echo
echo "[OK] Se instalaron $KO_COUNT módulos .ko."

echo
echo "Módulos instalados:"

find "$MODULE_DIR" -type f -name '*.ko' -print

if [[ ! -f "$MODULE_DIR/modules.dep" ]]; then
    error "No existe $MODULE_DIR/modules.dep"
fi

echo
echo "[OK] modules.dep generado:"
ls -lh "$MODULE_DIR/modules.dep"

# ==================================================
# INSTALACIÓN DEL KERNEL
# ==================================================

echo
echo "===== INSTALACIÓN DEL KERNEL ====="

cp -v \
    arch/x86/boot/bzImage \
    "$BOOT_DIR/vmlinuz-$KERNEL_VERSION-onyx"

cp -v \
    System.map \
    "$BOOT_DIR/System.map-$KERNEL_VERSION"

cp -v \
    .config \
    "$BOOT_DIR/config-$KERNEL_VERSION"

# ==================================================
# VERIFICACIÓN FINAL
# ==================================================

echo
echo "===== VERIFICACIÓN FINAL ====="

for archivo in \
    "$BOOT_DIR/vmlinuz-$KERNEL_VERSION-onyx" \
    "$BOOT_DIR/System.map-$KERNEL_VERSION" \
    "$BOOT_DIR/config-$KERNEL_VERSION"
do
    if [[ ! -f "$archivo" ]]; then
        error "No existe el archivo esperado: $archivo"
    fi
done

if [[ ! -d "$MODULE_DIR" ]]; then
    error "No existe el directorio esperado: $MODULE_DIR"
fi

echo
echo "Archivos instalados:"

ls -lh \
    "$BOOT_DIR/vmlinuz-$KERNEL_VERSION-onyx" \
    "$BOOT_DIR/System.map-$KERNEL_VERSION" \
    "$BOOT_DIR/config-$KERNEL_VERSION" \
    "$KERNEL_DIR/arch/x86/boot/bzImage"

echo
echo "Directorio de módulos:"
echo "$MODULE_DIR"

echo
echo "Cantidad de módulos .ko:"
echo "$KO_COUNT"

echo
echo "===== RESULTADO ====="

echo "[OK] Kernel: $BOOT_DIR/vmlinuz-$KERNEL_VERSION-onyx"
echo "[OK] System.map: $BOOT_DIR/System.map-$KERNEL_VERSION"
echo "[OK] Configuración: $BOOT_DIR/config-$KERNEL_VERSION"
echo "[OK] bzImage: $KERNEL_DIR/arch/x86/boot/bzImage"
echo "[OK] Módulos: $MODULE_DIR"
echo "[OK] Evidencia completa: $LOG_FILE"

echo
echo "[OK] KRN-011 completado correctamente."
echo "[OK] Compilación e instalación realizadas dentro del chroot Linux From Scratch."
