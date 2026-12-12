# KRN-013 — Habilitar red, DNS, tiempo y administración

Entrega offline para **ONYX OS sobre Linux From Scratch 13.1-systemd**. Continúa
la base de KRN-010 y la validación de arranque de KRN-012. El hostname previsto
es `onyx`; el volumen de referencia de KRN-009 es ext4 con UUID
`35aff4c3-b09a-4f70-ba0c-ee1608655e6d`.

La herramienta planifica y aplica la configuración de red por DHCP IPv4, la
resolución DNS con **systemd-resolved**, la sincronización de tiempo con
**systemd-timesyncd** y los servicios de administración de systemd. No instala
paquetes BLFS ni modifica el kernel, GRUB, las particiones o el cortafuegos.

> **La aplicación sobre LFS no está autorizada.** Los procedimientos de
> escritura permanecen documentados para una autorización posterior. Sigue
> pendiente la conectividad real. Registrar la salida de
> `verificar-postarranque.sh` dentro de ONYX tras arrancar y repetir tras
> reiniciar. La evidencia de ONYX real queda pendiente de Alejandra.
> Consulta [los resultados de laboratorio](resultados-pruebas.md)
> y conserva [la evidencia anterior](evidencia-krn013.txt).

## Decisiones de diseño

| Tema | Decisión |
| --- | --- |
| Base | LFS 13.1-systemd, systemd 261.2. |
| Red | `systemd-networkd` con `DHCP=ipv4` y `UseDomains=true`. |
| Interfaz | Por defecto `[Match] Type=ether`; evita adivinar `eth0`/`enp0s3` antes de arrancar. |
| DNS | `systemd-resolved`; `/etc/resolv.conf` enlaza al stub resolver. |
| Tiempo | `systemd-timesyncd` con servidores NTP de `pool.ntp.org` y respaldo de Cloudflare. |
| Zona | `America/Tegucigalpa`; se valida que exista en `zoneinfo` antes de escribir. |
| Administración | `systemd-logind`, `systemd-journald` persistente, `timedated`, `hostnamed`, `localed`; elevación local con `run0`/`su`/`sudo` si existe. |
| SSH / sudo | Fuera de alcance. Son paquetes BLFS; la herramienta solo audita si ya están instalados. |
| Escritura | Simulación por defecto. Aplicar exige `--apply`, dispositivo, UUID, montaje `rw` y confirmación interactiva. |

`systemd-networkd` y `systemd-resolved` se habilitan con enlaces de unidad
reales, no solo con archivos de configuración. El detalle de cada unidad,
dependencia y comando de inspección está en
[servicios-systemd.md](servicios-systemd.md).

## Contenido de la entrega

| Archivo | Función |
| --- | --- |
| `red_lfs.py` | Planificador, diagnóstico, aplicación, respaldo y reversión. |
| `configurar-red.sh` | Entrada directa al configurador. |
| `lanzador-red.sh` | Lanzador con comprobaciones de modo y terminal. |
| `ejecutar-red-dry-run.sh` | Simulación sin escrituras. |
| `ejecutar-red-apply.sh` | Aplicación explícita. |
| `diagnostico-red.sh` | Auditoría de solo lectura. |
| `verificar-postarranque.sh` | Comprobaciones de aceptación dentro de Onyx arrancado. |
| `test_red_lfs.py` | 55 pruebas aprobadas en Ubuntu WSL con Python 3.14.4 y raíces temporales. |
| `README.md` | Este documento. |
| `servicios-systemd.md` | Unidades, dependencias, activación y diagnóstico. |
| `configuracion-referencia.md` | Contenido exacto de los archivos administrados. |
| `integracion-kiara.md` | Procedimiento sobre la copia de Kiara. |
| `validacion.md` | Protocolo de evidencias y comandos de aceptación. |
| `resultados-pruebas.md` | Resultados de las pruebas de esta revisión. |
| `evidencia-krn013.txt` | Registro de evidencias para completar durante la validación. |
| `MANIFIESTO-ENTREGA.json` | Commit, rama, versión LFS y SHA-256 de los archivos. |

## Requisitos

- Ubuntu Live (o un anfitrión Linux equivalente) con Bash, Python 3.8 o
  posterior, `util-linux`, `findmnt`, `blkid` y `lsblk`.
- La raíz LFS 13.1-systemd montada en un directorio distinto de `/`.
- Para simular y diagnosticar: montaje `ro,noload`, sin submontajes.
- Para aplicar: montaje ext4 `rw` normal, volumen offline y sin otros escritores.
- systemd compilado con `systemd-networkd`, `systemd-resolved` y
  `systemd-timesyncd`. La entrega bloquea si faltan las unidades o binarios.
- Cuentas `systemd-network`, `systemd-resolve` y `systemd-timesync`, y grupo
  `systemd-journal`, tal como los crea LFS en el capítulo 7.
- Módulo `libnss_resolve.so.2` y una regla `hosts:` de NSS con `resolve`
  antes de `dns`.
- Para aplicar, una declaración coherente de LFS 13.1 en `/etc/lfs-release`,
  `/etc/os-release`, `/usr/lib/os-release` o `/etc/lsb-release`. Simulación y
  diagnóstico solo avisan si falta; la aplicación se bloquea para no escribir
  sobre una base no identificada.

La raíz de KRN-010 ya contiene `/etc/hostname`, `/etc/hosts`,
`/etc/nsswitch.conf`, `/etc/fstab` y las bases de cuentas. KRN-013 no las
reescribe; las valida y bloquea si no permiten la resolución o los servicios.

## Uso rápido

Define los valores reales del volumen. No copies el UUID de ejemplo sin
comprobarlo con `lsblk` y `blkid`.

```bash
read -r -p 'Punto de montaje exacto: ' LFS_ROOT
read -r -p 'Dispositivo de bloques: ' LFS_DEVICE
read -r -p 'UUID ext4 verificado: ' LFS_UUID

sudo bash scripts/krn-013/diagnostico-red.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"

sudo bash scripts/krn-013/ejecutar-red-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --hostname onyx
```

La simulación no crea archivos ni respaldos. `diagnostico-red.sh` analiza exclusivamente el plan de configuración offline: **no prueba conectividad real, DHCP, DNS ni persistencia tras un reinicio**. Para ello se usa `verificar-postarranque.sh` dentro de ONYX arrancado. El código de salida `0` indica
que el plan se puede aplicar; `2` indica bloqueos; `1` es un error de uso,
preparación o ejecución.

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
   sudo bash scripts/krn-013/ejecutar-red-apply.sh \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
     --hostname onyx
   ```

   El lanzador exige `sudo`, terminal interactiva y `--apply`. El configurador
   valida el montaje, el superblock y la raíz; muestra el plan y pide escribir
   el UUID completo y el hostname. Después fija el descriptor de la raíz,
   recalcula el plan y aborta si algo cambió. El respaldo se crea en
   `/.krn-013-respaldo-*/` con manifiesto y copias `0600`.

4. Vuelve a montar en solo lectura y repite la simulación. Debe indicar
   `[PLAN] Sin cambios de archivos ni enlaces.`:

   ```bash
   sudo umount -- "$LFS_ROOT"
   sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"
   sudo bash scripts/krn-013/ejecutar-red-dry-run.sh \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
     --hostname onyx
   ```

### Validación dentro de Onyx

Arranca la copia de prueba y ejecuta, como root:

```bash
set -o pipefail
sudo bash scripts/krn-013/verificar-postarranque.sh | tee /root/evidencia-krn013.txt
echo "codigo_postarranque=${PIPESTATUS[0]}"
```

El script no escribe configuración. Comprueba PID 1, unidades, DHCP,
direccionamiento, rutas, `/etc/resolv.conf`, `resolvectl`, `getent`, `ping`,
`timedatectl`, `timesyncd`, journal persistente y herramientas de
administración. Devuelve `0` solo si todo está comprobado, `2` ante fallos y `3` si hay comprobaciones pendientes (`REVISAR`). Para conservar el código a través de `tee`, utiliza `set -o pipefail`. Revisa y redacta la salida
antes de adjuntarla.

## Parámetros principales

| Parámetro | Efecto |
| --- | --- |
| `--root RUTA` | Raíz LFS. Obligatorio. |
| `--device RUTA` / `--uuid UUID` | Verificación del montaje ext4. Obligatorios al aplicar; opcionales en simulación/diagnóstico. |
| `--hostname NOMBRE` | Comprueba que coincida con `/etc/hostname`. |
| `--interface NOMBRE` | Fija `Name=` en el `.network`. Por defecto `auto` usa `Type=ether`. |
| `--dns IP ...` | DNS global en `resolved.conf.d`; complementa o sustituye al DNS de DHCP. |
| `--fallback-dns IP ...` | DNS de respaldo de systemd-resolved. |
| `--search-domain DOMINIO ...` | Dominios de búsqueda globales. |
| `--ntp HOST ...` | Servidores NTP de timesyncd. |
| `--fallback-ntp HOST ...` | Servidores NTP de respaldo. |
| `--timezone ZONA` | Zona horaria; por defecto `America/Tegucigalpa`. |
| `--no-persistent-journal` | No crea `/var/log/journal`. |
| `--no-enable-services` | No crea enlaces de habilitación; solo configura archivos. |

## Archivos administrados

| Ruta | Contenido |
| --- | --- |
| `/etc/systemd/network/10-onyx-dhcp.network` | `[Match] Type=ether` o `Name=...`, `DHCP=ipv4`, `UseDomains=true`. |
| `/etc/systemd/resolved.conf.d/90-onyx.conf` | `DNSSEC=no`, caché, stub listener y DNS/dominios opcionales. |
| `/etc/resolv.conf` | Enlace a `../run/systemd/resolve/stub-resolv.conf`. |
| `/etc/systemd/timesyncd.conf.d/90-onyx.conf` | `NTP=` y `FallbackNTP=`. |
| `/etc/systemd/journald.conf.d/90-onyx.conf` | `Storage=persistent` para el journal. |
| `/etc/localtime` | Enlace a `../usr/share/zoneinfo/America/Tegucigalpa`. |
| `/etc/adjtime` | Solo se crea si falta, con reloj de hardware en UTC. Si existe, se audita y no se reescribe. |
| `/var/log/journal` | Directorio `2755 root:systemd-journal` para journal persistente. |
| `/etc/systemd/system/*.wants/*` | Enlaces de habilitación de networkd, resolved y timesyncd, incluidas sus unidades `Also`; `dbus.socket` si existe. |

El contenido exacto y su justificación están en
[configuracion-referencia.md](configuracion-referencia.md).

## Criterios de aceptación

| Criterio | Cómo se cubre | Evidencia exigida |
| --- | --- | --- |
| Conectividad | DHCP IPv4 con networkd, ruta por defecto y enlace `routable`. | `ip`, `networkctl status`, `ping` y journal en la salida postarranque. |
| DNS | resolved habilitado, stub en `/etc/resolv.conf`, NSS con `resolve` y módulo presente. | `resolvectl status`, `resolvectl query`, `getent hosts`. |
| Tiempo | timesyncd habilitado, NTP configurado y zona validada. | `timedatectl`, `timedatectl timesync-status`, `NTPSynchronized=yes`. |
| Administración | logind, journald persistente, timedated/hostnamed/localed y elevación local auditada. | `systemctl`, `loginctl`, `journalctl --disk-usage`, `run0`/`su`. |
| Servicios documentados | Tabla de unidades, dependencias y activación. | [servicios-systemd.md](servicios-systemd.md). |
| Pruebas y comandos | Suite automatizada y protocolo reproducible. | [resultados-pruebas.md](resultados-pruebas.md), [validacion.md](validacion.md). |
| Cambios en el repositorio | Scripts, documentación y manifiesto con SHA-256. | `MANIFIESTO-ENTREGA.json`. |

## Reversión

El manifiesto identifica cada archivo, enlace y directorio creado, con sus
sumas, modos y destinos anteriores. Para revertir:

1. Localiza el respaldo de la ejecución y verifica el UUID y el montaje.
2. Restaura los archivos con copia y recrea los enlaces anteriores.
3. Retira las rutas que no existían solo si siguen coincidiendo con la suma o
   el destino aplicado.
4. Retira los directorios nuevos solo si están vacíos.
5. Si la reversión manual no es posible, usa la instantánea previa del
   volumen.

No borres el respaldo hasta que la validación postarranque esté cerrada.

## Pruebas

```bash
for script in scripts/krn-013/*.sh; do bash -n "$script" || exit; done
sudo python3 -B -m unittest -v scripts/krn-013/test_red_lfs.py
```

En Windows, ejecuta la suite con `python -B -m unittest -v ...`; las pruebas
omiten las comprobaciones que dependen de `chown` y de bits POSIX.

Las pruebas usan raíces temporales y no tocan la VM ni el VDI. Cubren
planificación, contenidos, permisos, enlaces, conflictos, respaldo,
idempotencia y reversión ante fallo inyectado. El resultado de esta revisión
está en [resultados-pruebas.md](resultados-pruebas.md).

## Límites y pendientes

- La configuración de red no puede demostrar conectividad sin arrancar Onyx.
- Con varias tarjetas Ethernet, `--interface auto` aplica DHCP a todas las que
  coincidan con `Type=ether`. Usa `--interface` para limitar el alcance.
- El nombre real de la interfaz se confirma con `ip link` tras el arranque,
  como advierte el capítulo 9.2 de LFS.
- `/etc/resolv.conf` queda como enlace sin destino hasta que systemd-resolved
  crea el stub en `/run`; esto es normal y se comprueba en el arranque.
- Si `/etc/adjtime` ya declara `LOCAL`, la herramienta avisa y no lo cambia.
  Cambiarlo a UTC puede desplazar el reloj y requiere decisión del operador.
- `sudo` y OpenSSH no forman parte de LFS 13.1. Si se necesitan, se instalan
  como paquetes BLFS en una incidencia aparte.
- Si `/etc` o `/var` están en volúmenes separados, la herramienta bloquea por
  seguridad; la base de KRN-010 se documentó como una única raíz ext4.
- No se contempla NetworkManager. Si está instalado, KRN-013 emite un aviso:
  usa systemd-networkd o NetworkManager, no ambos.
- La evidencia adjunta no sustituye la captura real de terminales, códigos de
  salida, identidad del VDI y hashes de la copia validada.

## Correcciones de revisión (KRN-013)

- Los archivos `.network` aplican por **primer nombre coincidente** en orden
  lexicográfico: un `05-*.network` puede impedir aplicar `10-onyx-dhcp.network`,
  mientras que un `20-*.network` coincidente queda ignorado. Véase
  `systemd.network(5)`. Las reglas de coincidencia muy específicas deben
  comprobarse contra la interfaz real.
- En los drop-ins de `resolved.conf.d`, `DNS=`, `FallbackDNS=` y `Domains=`
  acumulan valores y la asignación vacía reinicia la lista. Solo se bloquea
  si el resultado elimina valores expresamente configurados por KRN-013;
  añadidos posteriores generan información, no un bloqueo.
- El verificador tras arranque contrasta dirección IPv4 asignada y concesión
  `/run/systemd/netif/leases/<ifindex>`; ya no interpreta la palabra «DHCP»
  como prueba de concesión. Si no puede comprobarla, reporta `REVISAR` y
  devuelve estado no exitoso.
- DNS exige `systemd-resolved` activo, enlace stub correcto, inspección de
  servidores por enlace con `resolvectl dns`, y resolución efectiva.
- Registrar y comparar dos ejecuciones del verificador separadas por un
  reinicio real de ONYX. **La prueba real todavía no se ha realizado aquí.**
