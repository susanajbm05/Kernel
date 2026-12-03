#!/bin/bash
set -Eeuo pipefail

# ==================================================
# KRN-011 - VALIDACIÓN DEL KERNEL
# ==================================================

LFS="${LFS:-/mnt/lfs}"
KERNEL_VERSION="${KERNEL_VERSION:-7.1.8}"

BOOT_DIR="${BOOT_DIR:-$LFS/boot}"
MODULE_DIR="${MODULE_DIR:-$LFS/lib/modules/$KERNEL_VERSION}"
CONFIG="${CONFIG:-$BOOT_DIR/config-$KERNEL_VERSION}"

KERNEL_IMAGE="$BOOT_DIR/vmlinuz-$KERNEL_VERSION-onyx"
SYSTEM_MAP="$BOOT_DIR/System.map-$KERNEL_VERSION"

error() {
    echo "[ERROR] $*" >&2
    exit 1
}

check_file() {
    if [[ -f "$1" ]]; then
        echo "[OK] $1"
    else
        error "Falta el archivo: $1"
    fi
}

check_dir() {
    if [[ -d "$1" ]]; then
        echo "[OK] $1"
    else
        error "Falta el directorio: $1"
    fi
}

# ==================================================
# VALIDACIÓN DE RUTAS
# ==================================================

if [[ "$LFS" != /* ]]; then
    error "LFS debe ser una ruta absoluta."
fi

if [[ "$LFS" == "/" ]]; then
    error "No se permite validar usando LFS=/ para evitar confundir el anfitrión con el sistema LFS."
fi

if [[ ! -d "$LFS" ]]; then
    error "No existe la raíz LFS: $LFS"
fi

if [[ ! -f "$LFS/etc/os-release" ]]; then
    error "No existe $LFS/etc/os-release"
fi

if ! grep -qx 'NAME="Linux From Scratch"' "$LFS/etc/os-release"; then
    echo "[ERROR] La raíz indicada no fue identificada como Linux From Scratch."
    echo
    echo "Sistema detectado:"
    cat "$LFS/etc/os-release"
    exit 1
fi

# ==================================================
# CABECERA
# ==================================================

echo "======================================"
echo " KRN-011 - Validación del kernel Linux"
echo "======================================"
echo
echo "LFS:             $LFS"
echo "Kernel:          $KERNEL_VERSION"
echo "BOOT_DIR:        $BOOT_DIR"
echo "MODULE_DIR:      $MODULE_DIR"
echo "CONFIG:          $CONFIG"
echo

echo "===== IDENTIDAD DEL SISTEMA ====="
cat "$LFS/etc/os-release"
echo
echo "[OK] Raíz Linux From Scratch verificada."

# ==================================================
# ARCHIVOS DEL KERNEL
# ==================================================

echo
echo "===== ARCHIVOS DEL KERNEL ====="

check_file "$KERNEL_IMAGE"
check_file "$SYSTEM_MAP"
check_file "$CONFIG"

echo
echo "Detalle de archivos instalados:"

ls -lh \
    "$KERNEL_IMAGE" \
    "$SYSTEM_MAP" \
    "$CONFIG"

# ==================================================
# MÓDULOS
# ==================================================

echo
echo "===== MÓDULOS ====="

check_dir "$MODULE_DIR"

KO_COUNT="$(
    find "$MODULE_DIR" -type f -name '*.ko' | wc -l
)"

if [[ "$KO_COUNT" -gt 0 ]]; then
    echo "[OK] Se encontraron $KO_COUNT módulos .ko"
else
    error "No se encontraron módulos .ko en $MODULE_DIR"
fi

check_file "$MODULE_DIR/modules.dep"

echo
echo "Módulos .ko instalados:"

find "$MODULE_DIR" -type f -name '*.ko' -print

# ==================================================
# MODINFO
# ==================================================

echo
echo "===== MODINFO ====="

FIRST_MODULE="$(
    find "$MODULE_DIR" -type f -name '*.ko' -print -quit
)"

if [[ -z "$FIRST_MODULE" ]]; then
    error "No se encontró ningún módulo para validar con modinfo."
fi

if ! command -v modinfo >/dev/null 2>&1; then
    error "modinfo no está disponible en el sistema anfitrión."
fi

if ! modinfo "$FIRST_MODULE" >/dev/null 2>&1; then
    error "modinfo no pudo inspeccionar: $FIRST_MODULE"
fi

echo "[OK] modinfo puede inspeccionar módulos."
echo
echo "Módulo utilizado para la validación:"
echo "$FIRST_MODULE"
echo

modinfo "$FIRST_MODULE"

# ==================================================
# CONFIGURACIÓN DRM
# ==================================================

echo
echo "===== CONFIGURACIÓN DRM ====="

for opcion in \
    CONFIG_DRM=y \
    CONFIG_DRM_SIMPLEDRM=y \
    CONFIG_DRM_VMWGFX=y \
    CONFIG_DRM_FBDEV_EMULATION=y \
    CONFIG_FRAMEBUFFER_CONSOLE=y
do
    if grep -qx "$opcion" "$CONFIG"; then
        echo "[OK] $opcion"
    else
        error "No se encontró $opcion en $CONFIG"
    fi
done

# ==================================================
# SOPORTE DE ALMACENAMIENTO Y SISTEMA
# ==================================================

echo
echo "===== SOPORTE BÁSICO DEL SISTEMA ====="

for opcion in \
    CONFIG_EXT4_FS=y \
    CONFIG_ATA=y \
    CONFIG_SATA_AHCI=y \
    CONFIG_ATA_PIIX=y \
    CONFIG_DEVTMPFS=y \
    CONFIG_PROC_FS=y \
    CONFIG_SYSFS=y \
    CONFIG_TMPFS=y
do
    if grep -qx "$opcion" "$CONFIG"; then
        echo "[OK] $opcion"
    else
        error "No se encontró $opcion en $CONFIG"
    fi
done

# ==================================================
# RESULTADO
# ==================================================

echo
echo "===== RESULTADO ====="

echo "[OK] Kernel instalado: $KERNEL_IMAGE"
echo "[OK] System.map instalado: $SYSTEM_MAP"
echo "[OK] Configuración instalada: $CONFIG"
echo "[OK] Directorio de módulos: $MODULE_DIR"
echo "[OK] Módulos .ko encontrados: $KO_COUNT"
echo "[OK] modules.dep verificado"
echo "[OK] modinfo verificado"
echo "[OK] Configuración DRM verificada"
echo "[OK] Soporte básico del sistema verificado"

echo
echo "[OK] Validación KRN-011 completada correctamente."
