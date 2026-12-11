# Validación de KRN-015

La validación tiene tres niveles que no deben confundirse:

1. **Offline:** el configurador planifica, escribe y revierte sobre una copia
   montada. Demuestra idempotencia, contenidos, permisos, respaldo y
   conflictos. No demuestra que la GPU funcione.
2. **Construcción:** `construir-mesa.sh` verifica fuentes, compila e instala
   Mesa y sus dependencias. Demuestra que las bibliotecas quedaron instaladas.
3. **Postarranque:** dentro de Onyx arrancado se comprueban KMS, tarjetas,
   conectores, `/dev/dri`, `/dev/input`, ACL uaccess y bibliotecas. Es la
   evidencia de aceptación.

## Evidencia offline de esta revisión

Ejecutada en Windows con Python 3.13.14 y Git Bash 5.2.37, sin montar la VM ni
el VDI:

```bash
python -B -m unittest -v test_graficos_lfs.py
# 37 pruebas, todas aprobadas

python -m py_compile graficos_lfs.py
# código 0

for script in *.sh; do bash -n "$script" || exit; done
# código 0
```

Las pruebas usan raíces temporales con:

- kernel 7.1.8 simulado con `CONFIG_DRM`, `CONFIG_DRM_KMS_HELPER`,
  `CONFIG_INPUT`, `CONFIG_INPUT_EVDEV`, `I915`, `VMWGFX` y `SIMPLEDRM`;
- bibliotecas de Mesa, libinput y libevdev simuladas;
- `egl.pc` con versión de Mesa;
- unidades y binarios de `systemd-udevd` y `systemd-logind`;
- reglas base de udev;
- grupos `video` e `input`, y usuario de prueba;
- archivos previos, conflictos, respaldo e idempotencia;
- fallo inyectado en la segunda escritura y reversión.

No se ejecutaron montajes ext4 reales, `flock`, `chown` ni `fsync` de
directorios porque el entorno de prueba es Windows. Tampoco se compiló Mesa.
Esas rutas se ejercitan en Ubuntu Live y en el chroot al aplicar y construir.

## Evidencia de aplicación offline

Después de aplicar y volver a montar en `ro,noload`:

```bash
sudo bash scripts/krn-015/ejecutar-graficos-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara
printf 'codigo=%s\n' "$?"
```

Criterio: `[PLAN] Sin cambios de archivos ni enlaces.` y código `0`.

Comandos de metadatos:

```bash
sudo stat -c '%n %F %u:%g %a' \
  "$LFS_ROOT"/etc/udev/rules.d/70-onyx-graficos.rules \
  "$LFS_ROOT"/etc/modules-load.d/onyx-graficos.conf
sudo cat "$LFS_ROOT/etc/udev/rules.d/70-onyx-graficos.rules"
sudo find "$LFS_ROOT/etc/udev/rules.d" -maxdepth 1 -type f \
  -printf '%f\n' | sort
```

Criterios:

- Regla `70-onyx-graficos.rules` `0644 root:root`.
- `modules-load` `0644 root:root` solo si hay módulos; si no existe, el plan lo
  explicó.
- Ningún archivo `.rules` posterior sobrescribe `GROUP=`, `MODE=` o `uaccess`.

## Evidencia de construcción

Dentro del chroot, con las sumas completadas:

```bash
sudo bash scripts/krn-015/construir-mesa.sh \
  --sources /sources --jobs 2 \
  | tee /root/evidencia-krn015-construccion.txt
printf 'codigo=%s\n' "${PIPESTATUS[0]}"
```

Criterios:

- Las siete fuentes verificadas con SHA-256.
- `[OK]` para `libdrm.so.2`, `libEGL.so.1`, `libGLESv2.so.2`, `libgbm.so.1`,
  `libinput.so.10` y `libevdev.so.2`.
- Registro completo en `/sources/krn-015-construccion.log`.
- Sin uso de `--permitir-fuentes-sin-suma`.

Comprobaciones posteriores:

```bash
ldconfig -p | grep -E 'libEGL|libGLESv2|libgbm|libdrm|libinput|libevdev'
find /usr/lib/dri -maxdepth 1 -name '*_dri.so' -printf '%f\n' | sort
pkg-config --modversion egl gbm libdrm libinput
```

## Evidencia postarranque

Dentro de Onyx:

```bash
sudo bash scripts/krn-015/verificar-postarranque.sh \
  | tee /root/evidencia-krn015.txt
printf 'codigo=%s\n' "${PIPESTATUS[0]}"
```

El script no modifica nada. Registra:

| Comprobación | Comando principal | Criterio |
| --- | --- | --- |
| PID 1 | `ps -p 1 -o comm=` | `systemd` |
| Servicios | `systemctl is-active` | udevd y logind activos |
| Kernel | `grep CONFIG_DRM /boot/config-$(uname -r)` | DRM, KMS, input y evdev |
| Módulos | `lsmod` | Controlador DRM cargado |
| Tarjetas | `/sys/class/drm/card[0-9]*/status` | Tarjeta presente; conector conectado o VM sin pantalla explicada |
| Dispositivos | `ls -l /dev/dri` | `card0` y `renderD128` si existen |
| udev | `udevadm info --query=property` | `TAGS` con `uaccess` y `seat` |
| ACL | `getfacl /dev/dri/card0` | Usuario de la sesión con `rw` |
| Entrada | `/dev/input/event*`; `libinput list-devices` | Eventos y dispositivos enumerados |
| Mesa | `ldconfig -p`; `eglinfo`; `glxinfo -B` | Bibliotecas y renderizador |
| DRI | `ls /usr/lib/dri/*_dri.so` | Al menos un controlador |
| Asientos | `loginctl seat-status` | Dispositivos asignados al asiento |

`verificar-postarranque.sh` devuelve `2` si falta un servicio, el kernel no
habilita DRM/evdev, no hay `/dev/dri` o faltan bibliotecas. Un `[REVISAR]` no es
un fallo por sí solo, pero debe explicarse en la entrega.

## Trazabilidad que debe acompañar la evidencia

- Fecha y hora con zona horaria.
- `git rev-parse HEAD` y rama.
- Nombre de la VM, UUID del VDI base y del diferencial activo.
- Instantánea usada para la prueba y su relación con la cadena de padres.
- `lsblk`, `blkid -p`, `findmnt` del volumen.
- SHA-256 de los archivos administrados antes y después.
- Ruta del respaldo `/.krn-015-respaldo-*/manifiesto.json`.
- Versiones de los tarballs y sus sumas.
- Salidas completas con códigos de salida, no solo fragmentos.

## Redacción y privacidad

Antes de adjuntar:

- Oculta direcciones MAC y seriales de GPU si el entorno lo requiere.
- Sustituye dominios internos, IP públicas y nombres de usuarios por
  marcadores.
- No publiques `/etc/shadow`, `/etc/gshadow`, contraseñas, tokens ni claves.
- Revisa `dmesg` y `journalctl` por si contienen rutas o datos del equipo.
- Conserva los originales en un medio restringido y adjunta solo la copia
  redactada.

## Pendientes explícitos

- Captura real de `verificar-postarranque.sh` en la copia de Kiara.
- Construcción real de Mesa en el chroot, con sumas oficiales.
- Confirmación de que el controlador DRM de la VM (VMSVGA/vmwgfx) expone KMS.
- Confirmación de que la sesión de KDE recibe ACL `uaccess`.
- Confirmación de que `eglinfo` o `glxinfo -B` muestran un renderizador útil.
- Identificación de la instantánea o copia exacta usada para la prueba.
- Decisión sobre `amdgpu`/`nouveau`: si el contrato KDE se exige en hardware
  físico, recompilar el kernel.
