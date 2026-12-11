# KRN-015 — Habilitar DRM/KMS, Mesa, entrada y dispositivos gráficos

Entrega para **ONYX OS sobre Linux From Scratch 13.1-systemd**, systemd 261.2 y
kernel 7.1.8, sobre la base de **KRN-014** (D-Bus, Udev y Logind). El hostname
previsto es `onyx`. Esta entrega incluye su propio configurador, pruebas,
construcción de Mesa y verificación postarranque; no repite la configuración de
D-Bus, Udev y Logind que ya cubre KRN-014.

La herramienta audita el kernel y el espacio de usuario, y administra el acceso
a tarjetas DRM/KMS y dispositivos de entrada mediante udev, `modules-load.d` y
las reglas de asiento de **systemd-logind**. Complementa la entrega con un
procedimiento controlado para construir **libdrm, Wayland, libinput y Mesa**
desde fuentes verificadas de BLFS 13.1.

> Estado de esta revisión: planificación, aplicación, reversión y 37 pruebas
> automatizadas verificadas en raíces temporales. La construcción real de Mesa y
> la evidencia de arranque solo quedan acreditadas al ejecutar
> `construir-mesa.sh` y `verificar-postarranque.sh` en la copia de ONYX. El
> registro [evidencias/evidencia-krn015.txt](evidencias/evidencia-krn015.txt) queda preparado para
> completarse con esas salidas.

## Alcance

| Capa | Estado en esta entrega |
| --- | --- |
| DRM/KMS en el kernel | Se audita. El kernel 7.1.8 del destino incluye `CONFIG_DRM=y`, `DRM_KMS_HELPER`, `SIMPLEDRM`, `VMWGFX`, `VIRTIO_GPU`, `I915` y `FBDEV_EMULATION`. |
| Entrada en el kernel | Se audita: `INPUT_EVDEV`, `HID`, `USB_HID`, `ATKBD` y `PS/2`. |
| Permisos de dispositivos | Regla udev y `modules-load.d` de esta entrega. |
| Udev / Logind | Base de KRN-014; KRN-015 añade la regla `uaccess` para tarjetas y entrada. |
| Mesa y bibliotecas | `construir-mesa.sh` y auditoría de bibliotecas instaladas. |
| Asientos y sesión | `systemd-logind` + `uaccess`; auditoría de grupos y ACL. |
| KDE Plasma / Wayland | Fuera de alcance: BLFS los instala en una incidencia aparte. |

El kernel 7.1.8 del destino solo incluye controladores **Intel y virtuales**
(`i915`, `virtio_gpu`, `vmwgfx`, `simpledrm`). `amdgpu`, `radeon` y `nouveau`
están desactivados en `config-7.1.8`. Si el contrato KDE debe cumplirse en
hardware AMD o NVIDIA, hay que recompilar el kernel antes de usar esta entrega;
KRN-015 avisa de esa brecha pero no reescribe la configuración del kernel.

## Decisiones de diseño

| Tema | Decisión |
| --- | --- |
| Base | LFS 13.1-systemd, systemd 261.2, kernel 7.1.8, KRN-014 (`main` `fc0d130`). |
| Kernel | Solo auditoría. Se bloquea si faltan DRM/KMS o `INPUT_EVDEV`. |
| Controladores | Se exige al menos uno; se avisa si solo hay virtuales. |
| Acceso | `TAG+="uaccess"` para `card*`, `renderD*`, `event*` y `mouse*`; logind aplica la ACL al asiento activo. |
| Grupos | Se exigen `video` e `input` de LFS. `render` no lo crea LFS 13.1 y no es requisito. |
| Módulos | `modules-load.d` solo para controladores construidos como `=m`. Si todo es `=y`, no se crea archivo. |
| Mesa | Construcción separada con versiones y sumas declaradas; la herramienta no compila. |
| Escritura | Simulación por defecto. Aplicar exige `--apply`, dispositivo, UUID, montaje `rw` y confirmación interactiva. |
| Mesa al aplicar | Por defecto se bloquea si faltan bibliotecas; `--allow-missing-mesa` permite aplicar solo la configuración. |

## Contenido de la entrega

| Archivo | Función |
| --- | --- |
| `graficos_lfs.py` | Auditoría, planificación, aplicación, respaldo y reversión. |
| `configurar-graficos.sh` | Entrada directa al configurador. |
| `lanzador-graficos.sh` | Lanzador con comprobaciones de modo y terminal. |
| `ejecutar-graficos-dry-run.sh` | Simulación sin escrituras. |
| `ejecutar-graficos-apply.sh` | Aplicación explícita. |
| `diagnostico-graficos.sh` | Auditoría de solo lectura. |
| `construir-mesa.sh` | Construcción de libdrm, Wayland, libinput y Mesa. |
| `versiones-graficos.conf` | Versiones de referencia de BLFS 13.1. |
| `fuentes-graficos.sha256` | Sumas SHA-256 de los tarballs (se completan antes de compilar). |
| `verificar-postarranque.sh` | Comprobaciones de aceptación dentro de Onyx arrancado. |
| `test_graficos_lfs.py` | 37 pruebas automatizadas con raíces temporales. |
| `README.md` | Este documento. |
| `configuracion-referencia.md` | Contenido exacto de las reglas y opciones esperadas. |
| `integracion-kiara.md` | Procedimiento sobre la copia de Kiara. |
| `validacion.md` | Protocolo de evidencias y comandos de aceptación. |
| `resultados-pruebas.md` | Resultados de las pruebas de esta revisión. |
| `servicios-systemd.md` | udevd, logind, asientos y diagnóstico. |
| `evidencia-krn015.txt` | Registro de evidencias para completar durante la validación. |
| `MANIFIESTO-ENTREGA.json` | Rama, versión LFS y SHA-256 de los archivos. |

## Requisitos

- Ubuntu Live (o un anfitrión Linux equivalente) con Bash, Python 3.8 o
  posterior, `util-linux`, `findmnt`, `blkid` y `lsblk`.
- La raíz LFS 13.1-systemd montada en un directorio distinto de `/`.
- Para simular y diagnosticar: montaje `ro,noload`, sin submontajes.
- Para aplicar: montaje ext4 `rw` normal, volumen offline y sin otros escritores.
- Kernel con `CONFIG_DRM`, `CONFIG_DRM_KMS_HELPER`, `CONFIG_INPUT` y
  `CONFIG_INPUT_EVDEV`; al menos un controlador DRM/KMS.
- `/boot/config-<versión>` instalado en el destino, o `--kernel-config`.
- Unidades y binarios `systemd-udevd` y `systemd-logind`, y las herramientas
  `udevadm` y `loginctl`.
- Grupos `video` e `input` creados por LFS.
- Para aplicar sin `--allow-missing-mesa`: `libdrm`, Mesa EGL/GLES/GBM,
  `libinput` y `libevdev` instalados en la raíz.
- Para construir Mesa: chroot LFS, `meson`, `ninja`, `pkg-config`, compilador,
  `tar`, `xz` y los tarballs de las versiones declaradas.

## Uso rápido

Define los valores reales del volumen. No copies el UUID de ejemplo sin
comprobarlo con `lsblk` y `blkid`.

```bash
read -r -p 'Punto de montaje exacto: ' LFS_ROOT
read -r -p 'Dispositivo de bloques: ' LFS_DEVICE
read -r -p 'UUID ext4 verificado: ' LFS_UUID

sudo bash scripts/krn-015/diagnostico-graficos.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"

sudo bash scripts/krn-015/ejecutar-graficos-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara
```

La simulación no crea archivos ni respaldos. El código de salida `0` indica
que el plan se puede aplicar; `2` indica bloqueos; `1` es un error de uso,
preparación o ejecución.

### Construcción de Mesa

Dentro del chroot de Onyx, con los tarballs en `/sources` y las sumas
completadas en `fuentes-graficos.sha256`:

```bash
sudo bash scripts/krn-015/construir-mesa.sh \
  --sources /sources --jobs 2
```

El script verifica cada SHA-256, extrae en `/sources/krn-015-construccion`,
construye en orden `libdrm`, `wayland`, `wayland-protocols`, `libevdev`,
`mtdev`, `libinput` y `mesa`, instala en `/usr` y ejecuta `ldconfig`. Las
opciones de Mesa se pueden ajustar con `MESA_PLATAFORMAS`,
`MESA_GALLIUM_DRIVERS` y `MESA_VULKAN_DRIVERS`.

Para revisar sin compilar:

```bash
sudo bash scripts/krn-015/construir-mesa.sh --dry-run
```

Si aún no tienes las sumas, `--registrar-sumas` imprime las calculadas para que
las contrastes con BLFS antes de añadirlas. No uses
`--permitir-fuentes-sin-suma` en producción.

### Aplicación

1. Confirma la instantánea o copia de recuperación y que la raíz está
   desconectada de otros escritores.
2. Desmonta la raíz de solo lectura y vuelve a montarla en escritura normal:

   ```bash
   sudo umount -- "$LFS_ROOT"
   sudo mount -t ext4 -o rw -- "$LFS_DEVICE" "$LFS_ROOT"
   ```

3. Desde la raíz del repositorio, ejecuta el lanzador:

   ```bash
   sudo bash scripts/krn-015/ejecutar-graficos-apply.sh \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
     --usuario kiara
   ```

   El lanzador exige `sudo`, terminal interactiva y `--apply`. El configurador
   valida el montaje, el superblock y la raíz; muestra el plan y pide escribir
   el UUID completo y el hostname. Después fija el descriptor de la raíz,
   recalcula el plan y aborta si algo cambió. El respaldo se crea en
   `/.krn-015-respaldo-*/` con manifiesto y copias `0600`.

4. Vuelve a montar en solo lectura y repite la simulación. Debe indicar
   `[PLAN] Sin cambios de archivos ni enlaces.`:

   ```bash
   sudo umount -- "$LFS_ROOT"
   sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"
   sudo bash scripts/krn-015/ejecutar-graficos-dry-run.sh \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
     --usuario kiara
   ```

### Validación dentro de Onyx

Arranca la copia de prueba y ejecuta, como root:

```bash
sudo bash scripts/krn-015/verificar-postarranque.sh | tee /root/evidencia-krn015.txt
```

El script no escribe configuración. Comprueba PID 1, udevd, logind, la
configuración DRM/KMS del kernel, tarjetas y conectores, `/dev/dri`,
`/dev/input`, ACL uaccess, bibliotecas de Mesa, controladores DRI, `libinput`,
sesiones y asientos. Devuelve `2` si hay fallos críticos. Revisa y redacta la
salida antes de adjuntarla.

## Parámetros principales

| Parámetro | Efecto |
| --- | --- |
| `--root RUTA` | Raíz LFS. Obligatorio. |
| `--device RUTA` / `--uuid UUID` | Verificación del montaje ext4. Obligatorios al aplicar; opcionales en simulación/diagnóstico. |
| `--kernel-config RUTA` | Configuración del kernel a auditar. Por defecto busca `/boot/config-*` en la raíz. |
| `--usuario NOMBRE` | Audita que la cuenta exista y revise su pertenencia a `video`/`input`. |
| `--allow-missing-mesa` | Permite aplicar solo las reglas aunque falten bibliotecas de Mesa. |
| `--no-modules-load` | No crea `/etc/modules-load.d/onyx-graficos.conf`. |

## Archivos administrados

| Ruta | Contenido |
| --- | --- |
| `/etc/udev/rules.d/70-onyx-graficos.rules` | `uaccess` para `card*`, `renderD*`, `event*` y `mouse*`. |
| `/etc/modules-load.d/onyx-graficos.conf` | Módulos DRM/KMS y de entrada construidos como `=m`. Solo se crea si hay alguno. |

No se reescriben `/etc/passwd`, `/etc/group`, `/etc/fstab`, GRUB, el kernel ni
la configuración de KDE. El contenido exacto está en
[configuracion-referencia.md](configuracion-referencia.md).

## Criterios de aceptación

| Criterio | Cómo se cubre | Evidencia exigida |
| --- | --- | --- |
| DRM/KMS | Kernel con `CONFIG_DRM` y al menos un controlador; tarjetas y conectores visibles. | `verificar-postarranque.sh`, `/sys/class/drm`, `dmesg`. |
| Mesa | `libdrm`, EGL, GLES, GBM y controladores DRI instalados y detectados. | `ldconfig -p`, `eglinfo`, `glxinfo -B`, `construir-mesa.sh`. |
| Entrada | `INPUT_EVDEV`, `/dev/input/event*`, `libinput` operativo. | `libinput list-devices`, `udevadm info`. |
| Dispositivos | `uaccess` aplicado a la sesión activa; ACL en `/dev/dri` y `/dev/input`. | `getfacl`, `loginctl seat-status`, `udevadm info`. |
| Servicios | `systemd-udevd` y `systemd-logind` activos. | `systemctl status`, `loginctl`. |
| Pruebas | Suite automatizada y protocolo reproducible. | [resultados-pruebas.md](resultados-pruebas.md), [validacion.md](validacion.md). |
| Cambios en el repositorio | Scripts, documentación y manifiesto con SHA-256. | `MANIFIESTO-ENTREGA.json`. |

## Reversión

El manifiesto identifica cada archivo y directorio creado, con sus sumas, modos
y contenidos anteriores. Para revertir:

1. Localiza el respaldo de la ejecución y verifica el UUID y el montaje.
2. Restaura las copias y los archivos anteriores.
3. Retira las rutas que no existían solo si siguen coincidiendo con la suma
   aplicada.
4. Retira los directorios nuevos solo si están vacíos.
5. Si la reversión manual no es posible, usa la instantánea previa del volumen.

La construcción de Mesa no la revierte este manifiesto: usa la instantánea o
vuelve a instalar el paquete anterior.

## Pruebas

```bash
for script in scripts/krn-015/*.sh; do bash -n "$script" || exit; done
sudo python3 -B -m unittest -v scripts/krn-015/test_graficos_lfs.py
python3 -m py_compile scripts/krn-015/graficos_lfs.py
```

En Windows, ejecuta la suite con `python -B -m unittest -v ...`; las pruebas
omiten las comprobaciones que dependen de `chown` y de bits POSIX.

Las pruebas usan raíces temporales y no tocan la VM ni el VDI. Cubren
planificación, contenidos, módulos, kernel, Mesa, grupos, conflictos de udev,
respaldo, idempotencia y reversión ante fallo inyectado. El resultado de esta
revisión está en [resultados-pruebas.md](resultados-pruebas.md).

## Límites y pendientes

- La configuración offline no demuestra que el hardware real tenga KMS, que la
  GPU acelere ni que la sesión gráfica inicie.
- La construcción de Mesa no se ejecutó en esta revisión: requiere el chroot,
  las fuentes y las sumas reales. El script se validó sintácticamente.
- El kernel 7.1.8 del destino no incluye `amdgpu`, `radeon` ni `nouveau`. El
  contrato KDE que los exige no se cumple sin recompilar el kernel.
- El grupo `render` no existe en LFS 13.1 y no se crea aquí. KRN-015 usa
  `uaccess`; si una herramienta headless lo necesita, se crea en una incidencia
  de cuentas y grupos.
- KDE Plasma, Wayland, XWayland y los paquetes BLFS asociados quedan fuera de
  esta entrega; KRN-015 solo prepara kernel, Mesa y acceso a dispositivos.
- Si `/etc/udev` está en un volumen separado, la herramienta bloquea por
  seguridad; el destino se asume como una única raíz ext4.
- La evidencia adjunta no sustituye la captura real de terminales, códigos de
  salida, identidad del VDI y hashes de la copia validada.
