# Integración de KRN-015 en la copia de Kiara

Procedimiento para la copia de ONYX OS sobre **LFS 13.1-systemd**,
systemd 261.2 y kernel 7.1.8, sobre la base de KRN-014 (D-Bus, Udev y Logind). Trabaja desde Ubuntu Live con la VM detenida y el
volumen sin otros escritores.

## 1. Identifica el volumen y el kernel

```bash
lsblk -o NAME,TYPE,SIZE,FSTYPE,UUID,MOUNTPOINTS
sudo blkid -p -- "$LFS_DEVICE"
findmnt --mountpoint "$LFS_ROOT" \
  -o TARGET,SOURCE,FSTYPE,FSROOT,UUID,VFS-OPTIONS,FS-OPTIONS
```

Confirma que el UUID y la raíz corresponden a la copia de Kiara. El volumen de
referencia es `/dev/sda1`, ext4, UUID
`35aff4c3-b09a-4f70-ba0c-ee1608655e6d`; una copia puede tener otro UUID.

Monta en solo lectura y sin recuperación del journal:

```bash
sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"
```

Comprueba que el kernel instalado en la raíz está presente:

```bash
ls -l "$LFS_ROOT/boot/config-"* "$LFS_ROOT/boot/vmlinuz-"*
```

## 2. Diagnóstico y simulación

```bash
sudo bash scripts/krn-015/diagnostico-graficos.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara

sudo bash scripts/krn-015/ejecutar-graficos-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara
```

Revisa:

- Que no haya bloqueos por kernel, Mesa, grupos, unidades o conflictos de udev.
- Que el plan solo incluya `70-onyx-graficos.rules` y, si corresponde,
  `onyx-graficos.conf`.
- Que `video` e `input` existan en `/etc/group`.
- Que la salida de Mesa muestre la versión detectada o un aviso claro.
- Que el aviso por `amdgpu`/`nouveau` no aplique a la VM de prueba; si aplica,
  decide si se recompila el kernel.

Si el plan muestra `[BLOQUEADO]`, no apliques. Corrige la causa en la copia o
en la configuración de entrada y repite.

## 3. Construcción de Mesa (dentro del chroot)

La construcción se ejecuta dentro de la copia, no desde Ubuntu Live. Arranca o
entra al chroot de Onyx con las fuentes en `/sources`:

```bash
sudo chroot "$LFS_ROOT" /usr/bin/env -i \
  HOME=/root TERM="$TERM" PATH=/usr/bin:/usr/sbin \
  /bin/bash --login
```

Dentro del chroot:

```bash
cd /sources
sha256sum libdrm-2.4.127.tar.xz mesa-25.2.5.tar.xz
# Contrasta las sumas con BLFS 13.1 y añádelas a fuentes-graficos.sha256.
```

Si el repositorio está montado dentro del chroot, ejecuta:

```bash
sudo bash /ruta/al/repositorio/scripts/krn-015/construir-mesa.sh \
  --sources /sources --jobs 2 --dry-run
sudo bash /ruta/al/repositorio/scripts/krn-015/construir-mesa.sh \
  --sources /sources --jobs 2
```

El script:

1. Comprueba root, LFS 13.1 y aislamiento del chroot.
2. Verifica las sumas SHA-256 de los siete tarballs.
3. Extrae en `/sources/krn-015-construccion`.
4. Construye e instala `libdrm`, `wayland`, `wayland-protocols`, `libevdev`,
   `mtdev`, `libinput` y `mesa`.
5. Ejecuta `ldconfig` y comprueba las bibliotecas principales.
6. Registra todo en `/sources/krn-015-construccion.log`.

No uses `--permitir-fuentes-sin-suma` en la copia real.

## 4. Aplicación de las reglas

Conserva una instantánea o copia recuperable anterior. Desmonta y monta en
escritura normal:

```bash
sudo umount -- "$LFS_ROOT"
sudo mount -t ext4 -o rw -- "$LFS_DEVICE" "$LFS_ROOT"
```

Ejecuta desde una terminal interactiva:

```bash
sudo bash scripts/krn-015/ejecutar-graficos-apply.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara
```

El lanzador pide el UUID completo y el hostname. El configurador crea el
respaldo `/.krn-015-respaldo-*/`, escribe de forma atómica y valida el estado
resultante. Guarda la ruta del manifiesto.

## 5. Comprobación offline posterior

```bash
sudo umount -- "$LFS_ROOT"
sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"

sudo bash scripts/krn-015/ejecutar-graficos-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --usuario kiara
```

Debe terminar con `[PLAN] Sin cambios de archivos ni enlaces.` y código `0`.
Comprueba además:

```bash
sudo stat -c '%n %U:%G %a' \
  "$LFS_ROOT"/etc/udev/rules.d/70-onyx-graficos.rules \
  "$LFS_ROOT"/etc/modules-load.d/onyx-graficos.conf
sudo cat "$LFS_ROOT/etc/udev/rules.d/70-onyx-graficos.rules"
sudo cat "$LFS_ROOT/etc/modules-load.d/onyx-graficos.conf"
```

El archivo `modules-load` puede no existir si todos los controladores están
integrados en el kernel; es correcto.

## 6. Validación en Onyx arrancado

Arranca una copia apta para pruebas con autorización separada. Dentro de Onyx:

```bash
sudo bash scripts/krn-015/verificar-postarranque.sh \
  | tee /root/evidencia-krn015-$(date +%F).txt
```

Adjunta la salida completa, los códigos de salida, la fecha con zona horaria,
la identidad del VDI y del medio diferencial, y la revisión del repositorio.
Redacta direcciones MAC, dominios internos, nombres de usuarios y cualquier
dato que no deba publicarse.

Criterios mínimos:

- `systemd-udevd` y `systemd-logind` activos.
- Kernel con `CONFIG_DRM`, `CONFIG_DRM_KMS_HELPER`, `CONFIG_INPUT` y
  `CONFIG_INPUT_EVDEV`; al menos un controlador DRM/KMS.
- `/dev/dri/card0` y, si la GPU lo expone, `/dev/dri/renderD128`.
- Al menos un conector `connected` o una explicación de la VM sin pantalla.
- `/dev/input/event*` presente y `libinput list-devices` sin errores.
- `ldconfig -p` encuentra libdrm, EGL, GLES, GBM, libinput y libevdev.
- `eglinfo` o `glxinfo -B` muestran un renderizador (hardware o software).
- La sesión activa tiene ACL `uaccess` sobre `/dev/dri/card0`.

## 7. Reversión

Si hay que revertir:

1. Identifica el respaldo de la ejecución y el UUID.
2. Monta la raíz en escritura y revisa `manifiesto.json`.
3. Restaura las copias y retira las rutas nuevas solo si coinciden con la suma
   aplicada.
4. Retira los directorios nuevos si están vacíos.
5. Si la reversión manual falla, restaura la instantánea previa.

La construcción de Mesa no se revierte con este manifiesto. Si hay que
desinstalarla, vuelve a la instantánea anterior a `construir-mesa.sh`.

No borres el respaldo hasta que la validación postarranque esté cerrada.

## 8. Qué no hace esta entrega

- No recompila el kernel ni añade `amdgpu`/`nouveau`; eso queda fuera de esta
  entrega.
- No instala KDE Plasma, Wayland, XWayland ni el resto de BLFS.
- No crea cuentas ni grupos; eso queda fuera de esta entrega.
- No configura una IP, DNS ni hora; eso queda fuera de esta entrega.
- No sustituye la evidencia de arranque: la configuración offline no prueba
  que la GPU tenga KMS, que Mesa acelere ni que la sesión gráfica inicie.
