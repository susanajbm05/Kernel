# Integración de KRN-013 en la copia de Kiara

Procedimiento para la copia de ONYX OS sobre **LFS 13.1-systemd** que ya pasó
KRN-010 y KRN-012. Trabaja desde Ubuntu Live con la VM detenida y el volumen
sin otros escritores.

## 1. Identifica el volumen

```bash
lsblk -o NAME,TYPE,SIZE,FSTYPE,UUID,MOUNTPOINTS
sudo blkid -p -- "$LFS_DEVICE"
findmnt --mountpoint "$LFS_ROOT" \
  -o TARGET,SOURCE,FSTYPE,FSROOT,UUID,VFS-OPTIONS,FS-OPTIONS
```

Confirma que el UUID y la raíz corresponden a la copia de Kiara. El volumen de
KRN-009 se registró como `/dev/sda1`, ext4, UUID
`35aff4c3-b09a-4f70-ba0c-ee1608655e6d`. Una copia puede tener otro UUID.

Monta en solo lectura y sin recuperación del journal:

```bash
sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"
```

## 2. Diagnóstico y simulación

```bash
sudo bash scripts/krn-013/diagnostico-red.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"

sudo bash scripts/krn-013/ejecutar-red-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --hostname onyx
```

Revisa:

- Que no haya bloqueos por unidades, cuentas, NSS, versión o conflictos.
- Que el plan solo incluya las rutas de KRN-013.
- Que ningún `.network` anterior coincida con la interfaz.
- Que `/etc/adjtime` no esté en `LOCAL`; si lo está, decide si se deja o se
  corrige por separado.
- Que la zona `America/Tegucigalpa` exista en `zoneinfo`.

Si el plan muestra `[BLOQUEADO]`, no apliques. Corrige la causa en la copia o
en la configuración de entrada y repite.

## 3. Aplicación

Conserva una instantánea o copia recuperable anterior. Desmonta y monta en
escritura normal:

```bash
sudo umount -- "$LFS_ROOT"
sudo mount -t ext4 -o rw -- "$LFS_DEVICE" "$LFS_ROOT"
```

Ejecuta desde una terminal interactiva:

```bash
sudo bash scripts/krn-013/ejecutar-red-apply.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --hostname onyx
```

El lanzador pide el UUID completo y el hostname. El configurador crea el
respaldo `/.krn-013-respaldo-*/`, escribe de forma atómica y valida el estado
resultante. Guarda la ruta del manifiesto.

## 4. Comprobación offline posterior

```bash
sudo umount -- "$LFS_ROOT"
sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"

sudo bash scripts/krn-013/ejecutar-red-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --hostname onyx
```

Debe terminar con `[PLAN] Sin cambios de archivos ni enlaces.` y código `0`.
Comprueba además:

```bash
sudo findmnt --verify --tab-file "$LFS_ROOT/etc/fstab"
sudo stat -c '%n %U:%G %a' \
  "$LFS_ROOT"/etc/systemd/network/10-onyx-dhcp.network \
  "$LFS_ROOT"/etc/systemd/resolved.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/systemd/timesyncd.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/systemd/journald.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/adjtime \
  "$LFS_ROOT"/var/log/journal
sudo readlink "$LFS_ROOT/etc/resolv.conf"
sudo readlink "$LFS_ROOT/etc/localtime"
```

El enlace `/etc/resolv.conf` aparecerá sin destino hasta el arranque; es
esperado.

## 5. Validación en Onyx arrancado

Arranca una copia apta para pruebas con autorización separada. Dentro de Onyx:

```bash
sudo bash scripts/krn-013/verificar-postarranque.sh \
  | tee /root/evidencia-krn013-$(date +%F).txt
```

Adjunta la salida completa, los códigos de salida, la fecha con zona horaria,
la identidad del VDI y del medio diferencial, y la revisión del repositorio.
Redacta direcciones MAC, dominios internos, nombres de usuarios y cualquier
dato que no deba publicarse.

Criterios mínimos:

- `systemd-networkd`, `systemd-resolved`, `systemd-timesyncd`,
  `systemd-logind` y `systemd-journald` activos.
- Interfaz con dirección IPv4, ruta por defecto y `State: routable`.
- `resolvectl query example.com` y `getent hosts example.com` resuelven.
- `timedatectl` muestra `NTPSynchronized=yes`.
- `journalctl --disk-usage` escribe en `/var/log/journal`.
- `networkctl status`, `ip`, `resolvectl status` y `timedatectl` sin errores.

## 6. Reversión

Si hay que revertir:

1. Identifica el respaldo de la ejecución y el UUID.
2. Monta la raíz en escritura y revisa `manifiesto.json`.
3. Restaura las copias, recrea los enlaces anteriores y retira las rutas
   nuevas solo si coinciden con la suma aplicada.
4. Retira los directorios nuevos si están vacíos.
5. Si la reversión manual falla, restaura la instantánea previa.

No borres el respaldo hasta que la validación postarranque esté cerrada.

## 7. Qué no hace esta entrega

- No instala `sudo`, OpenSSH ni otros paquetes BLFS.
- No cambia el kernel, GRUB, las particiones ni el cortafuegos.
- No configura una IP estática ni IPv6 manual.
- No modifica cuentas ni contraseñas.
- No sustituye la evidencia de arranque: la configuración offline no prueba
  conectividad, DNS ni sincronización reales.
