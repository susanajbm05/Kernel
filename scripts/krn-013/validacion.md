# Validación de KRN-013

La validación tiene dos niveles que no deben confundirse:

1. **Offline:** el configurador planifica, escribe y revierte sobre una copia
   montada. Demuestra idempotencia, contenidos, permisos, respaldo y
   conflictos. No demuestra conectividad.
2. **Postarranque:** dentro de Onyx arrancado se comprueba DHCP, rutas, DNS,
   NTP, servicios y administración. Es la evidencia de aceptación.

> **La aplicación sobre LFS no está autorizada.** Los pasos de escritura
> quedan pendientes de autorización expresa. La conectividad real de ONYX
> sigue pendiente de la evidencia de Alejandra. La suite vigente tiene 55
> pruebas aprobadas en Ubuntu WSL con Python 3.14.4. Consulta
> [los resultados de laboratorio](resultados-pruebas.md).

## Evidencia offline histórica del paquete original

Ejecutada en Windows con Python 3.13.14 y Git Bash 5.2.37, sin montar la VM ni
el VDI:

```bash
python -B -m unittest -v test_red_lfs.py
# 37 pruebas, todas aprobadas

python -m py_compile red_lfs.py
# código 0

for script in *.sh; do bash -n "$script" || exit; done
# código 0
```

Las pruebas usan raíces temporales con:

- unidades de systemd 261.2 simuladas;
- cuentas `systemd-network`, `systemd-resolve`, `systemd-timesync` y grupo
  `systemd-journal`;
- `libnss_resolve.so.2` y política NSS;
- `zoneinfo/America/Tegucigalpa`;
- archivos y enlaces previos, conflictos, respaldo e idempotencia;
- fallo inyectado en la segunda escritura y reversión.

No se ejecutaron montajes ext4 reales, `flock`, `chown` ni `fsync` de
directorios porque el entorno de prueba es Windows. Esas rutas se ejercitan en
Ubuntu Live al aplicar sobre la copia.

## Evidencia de aplicación offline

Después de aplicar y volver a montar en `ro,noload`:

```bash
sudo bash scripts/krn-013/ejecutar-red-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" \
  --hostname onyx
printf 'codigo=%s\n' "$?"
```

Criterio: `[PLAN] Sin cambios de archivos ni enlaces.` y código `0`.

Comandos de metadatos:

```bash
sudo stat -c '%n %F %u:%g %a' \
  "$LFS_ROOT"/etc/systemd/network/10-onyx-dhcp.network \
  "$LFS_ROOT"/etc/systemd/resolved.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/systemd/timesyncd.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/systemd/journald.conf.d/90-onyx.conf \
  "$LFS_ROOT"/etc/adjtime \
  "$LFS_ROOT"/var/log/journal
sudo readlink -- "$LFS_ROOT/etc/resolv.conf"
sudo readlink -- "$LFS_ROOT/etc/localtime"
sudo find "$LFS_ROOT/etc/systemd/system" -maxdepth 3 -type l \
  -printf '%p -> %l\n' | sort
```

Criterios:

- Archivos de configuración `0644 root:root`.
- `/var/log/journal` `2755 root:systemd-journal`.
- `/etc/resolv.conf -> ../run/systemd/resolve/stub-resolv.conf`.
- `/etc/localtime -> ../usr/share/zoneinfo/America/Tegucigalpa`.
- Enlaces de networkd, resolved y timesyncd presentes.
- Ningún enlace de logind/journald/timedated como si fueran habilitables.

## Evidencia postarranque

Dentro de ONYX arrancado, guardar la primera salida y su código.

```bash
sudo bash scripts/krn-013/verificar-postarranque.sh 2>&1 | tee evidencia-postarranque-1.txt
printf 'codigo_verificador=%s\n' "${PIPESTATUS[0]}" | tee -a evidencia-postarranque-1.txt
```

Tras reiniciar ONYX, repetir con `evidencia-postarranque-2.txt` y guardar
su código de salida independiente. Mantener ambas evidencias.

El script no modifica nada. Registra:

| Comprobación | Comando principal | Criterio |
| --- | --- | --- |
| PID 1 | `ps -p 1 -o comm=`; `readlink -f /proc/1/exe` | `systemd` |
| Estado general | `systemctl is-system-running`; `systemctl --failed` | `running` o incidencias explicadas |
| Servicios | `systemctl is-enabled/is-active` | networkd, resolved, timesyncd activos y habilitados; logind/journald activos |
| Enlaces | `ip -brief link`; `networkctl list/status` | interfaz con `State: routable` |
| Dirección y ruta | `ip -4 address`; `ip -4 route` | IPv4 y ruta por defecto |
| DHCP | `networkctl status <iface>` | concesión y DNS visibles |
| Resolv.conf | `ls -l`; `readlink -f`; `cat` | enlace al stub y contenido de resolved |
| DNS | `resolvectl status`; `resolvectl query`; `getent hosts` | resuelve `example.com` y `localhost` |
| Conectividad | `ping -c 3 1.1.1.1`; `ping -c 3 example.com` | Informativo: responde si ICMP está permitido; DNS se acredita con `resolvectl`/`getent`. |
| Tiempo | `timedatectl`; `timedatectl timesync-status` | `NTPSynchronized=yes` |
| Zona | `timedatectl show -p Timezone`; `readlink -f /etc/localtime` | `America/Tegucigalpa` |
| Administración | `loginctl`; `localectl`; `journalctl --disk-usage` | servicios activos y journal persistente |
| Elevación | `command -v run0 sudo su`; `getent group wheel` | al menos una vía local |

El verificador devuelve `0` si todas las comprobaciones pasan, `2` si
hay fallos y `3` si solo hay pendientes. Prioriza `2` si coinciden fallos y
pendientes.

Para revisar la procedencia de DNS, conservar la configuración global de
resolved y sus fragmentos, el DNS por enlace, el archivo `.network` que
seleccionó networkd y los DNS del lease DHCP cuya dirección coincide con la
IPv4 activa. Revisar también los drop-ins del archivo `.network`. Que un DNS
del lease aparezca en resolved documenta la coincidencia entre ambas
fuentes y permite investigar el origen efectivo.

Para resolver un `[Match]` indeterminado, registrar el nombre, tipo, MAC,
driver y ruta de la interfaz real mediante `networkctl status`,
`ip link show`, `udevadm info` y `ethtool -i` cuando esté disponible.

## Trazabilidad que debe acompañar la evidencia

- Fecha y hora con zona horaria.
- `git rev-parse HEAD` y rama.
- Nombre de la VM, UUID del VDI base y del diferencial activo.
- Instantánea usada para la prueba y su relación con la cadena de padres.
- `lsblk`, `blkid -p`, `findmnt` del volumen.
- SHA-256 de los archivos administrados antes y después.
- Ruta del respaldo `/.krn-013-respaldo-*/manifiesto.json`.
- Salidas completas con códigos de salida, no solo fragmentos.

## Redacción y privacidad

Antes de adjuntar:

- Oculta direcciones MAC si el entorno lo requiere.
- Sustituye dominios internos, IP públicas y nombres de usuarios por
  marcadores.
- No publiques `/etc/shadow`, `/etc/gshadow`, contraseñas, tokens ni claves.
- Revisa `journalctl` por si contiene rutas o datos del equipo.
- Conserva los originales en un medio restringido y adjunta solo la copia
  redactada.

## Pendientes explícitos

- Captura real de `verificar-postarranque.sh` en la copia de Kiara.
- Confirmación del nombre de interfaz con `ip link`.
- Confirmación de que el DHCP de la VM entrega DNS y ruta.
- Confirmación de `NTPSynchronized=yes` con el cortafuegos/NAT reales.
- Confirmación de que `/var/log/journal` recibe registros tras un reinicio.
- Identificación de la instantánea o copia exacta usada para la prueba.


## Revisión del supervisor — validación tras arranque

El diagnóstico de la raíz offline **no verifica conectividad**. El test de
postarranque es el único que puede acreditar red efectiva, DHCP, DNS y NTP.
Ejecutarlo en ONYX como root, registrar la salida, el código con `PIPESTATUS[0]`
y el momento del arranque; repetirlo tras reiniciar ONYX para demostrar
persistencia. No sustituir por pruebas ejecutadas en Ubuntu Live o WSL.

El verificador distingue `OK`, `FALTA` y `REVISAR`. Códigos finales:
`0` = sin fallos ni pendientes; `2` = al menos un fallo; `3` = sin fallos,
pero con una o más verificaciones pendientes. Para DHCP requiere evidencia
concesión-IPv4 de networkd consistente con la dirección asignada. Validar
que la conectividad funcione también mediante la ruta predeterminada y
resolución con `resolvectl` y NSS. Los resultados de este punto están
**pendientes**, no pueden declararse aprobados antes de ejecutar ONYX.
