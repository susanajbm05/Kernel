# Configuración de referencia de KRN-013

Contenido previsto para una instalación con hostname `onyx`, DHCP IPv4, DNS
de DHCP y zona `America/Tegucigalpa`. Los valores entre `<>` son opcionales y
solo aparecen si se pasan por línea de comandos.

## Red

`/etc/systemd/network/10-onyx-dhcp.network`:

```ini
# KRN-013 - ONYX OS
# Red IPv4 por DHCP para systemd-networkd.
# Archivo administrado por scripts/krn-013. No editar a mano.
[Match]
Type=ether

[Network]
DHCP=ipv4

[DHCPv4]
UseDomains=true
```

Con `--interface enp0s3`, `Type=ether` se sustituye por `Name=enp0s3`.

`Type=ether` evita depender de un nombre que LFS solo asigna cuando arranca
systemd-udevd. Si la VM tiene más de una tarjeta Ethernet, usa `--interface`
para no aplicar DHCP a todas.

## DNS

`/etc/systemd/resolved.conf.d/90-onyx.conf`:

```ini
# KRN-013 - ONYX OS
# DNS gestionado por systemd-resolved. LFS 13.1 compila systemd con
# -Ddefault-dnssec=no; no se habilita validación DNSSEC.
[Resolve]
DNSSEC=no
Cache=yes
DNSStubListener=yes
<DNS=...>
<FallbackDNS=...>
<Domains=...>
```

`/etc/resolv.conf`:

```text
../run/systemd/resolve/stub-resolv.conf
```

Es un enlace simbólico relativo. systemd-resolved crea el destino
`/run/systemd/resolve/stub-resolv.conf` al arrancar. Si la raíz ya tenía un
`resolv.conf` regular, se copia al respaldo antes de sustituirlo.

La regla de NSS debe ser compatible con el capítulo 8.5 de LFS y con KRN-010:

```text
hosts: mymachines resolve [!UNAVAIL=return] files myhostname dns
```

`resolve` debe preceder a `dns`; de lo contrario glibc consultaría DNS sin
pasar por la caché de systemd-resolved.

## Tiempo

`/etc/systemd/timesyncd.conf.d/90-onyx.conf`:

```ini
# KRN-013 - ONYX OS
[Time]
NTP=0.pool.ntp.org 1.pool.ntp.org 2.pool.ntp.org 3.pool.ntp.org
FallbackNTP=time.cloudflare.com
```

`/etc/localtime`:

```text
../usr/share/zoneinfo/America/Tegucigalpa
```

`/etc/adjtime`, solo si no existía:

```text
0.0 0 0.0
0
UTC
```

Si `/etc/adjtime` ya existe, la herramienta no lo reescribe. Un valor `LOCAL`
genera un aviso porque systemd-timesyncd no actualiza el RTC en ese modo.

## Administración

- `/var/log/journal` con modo `2755`, propietario `root` y grupo
  `systemd-journal`. Habilita el journal persistente.
- `/etc/systemd/journald.conf.d/90-onyx.conf` con `Storage=persistent` para
  que journald no lo descarte aunque la configuración base diga `auto` o
  `volatile`.
- Enlaces de habilitación de networkd, resolved y timesyncd en
  `/etc/systemd/system/*.wants/`; `dbus.socket` también si está instalado.
- Alias D-Bus de las tres unidades en `/etc/systemd/system/`.
- No se crean enlaces para logind/journald/timedated/hostnamed/localed: no
  tienen `[Install]` y se activan por D-Bus o socket.
- No se instalan `sudo` ni OpenSSH. La elevación local se documenta con
  `run0` (incluido en systemd 261.2), `sudo` si ya existe o `su`.

## Modos y propietarios

| Ruta | Modo | UID:GID |
| --- | --- | --- |
| `etc/systemd/network/10-onyx-dhcp.network` | `0644` | `0:0` |
| `etc/systemd/resolved.conf.d/90-onyx.conf` | `0644` | `0:0` |
| `etc/systemd/timesyncd.conf.d/90-onyx.conf` | `0644` | `0:0` |
| `etc/systemd/journald.conf.d/90-onyx.conf` | `0644` | `0:0` |
| `etc/adjtime` | `0644` | `0:0` |
| `var/log/journal` | `2755` | `0:systemd-journal` |
| Enlaces de unidad | — | `0:0` |

Los archivos nuevos se escriben con un temporal en el mismo directorio,
`fsync`, `chmod`, `chown` cuando el anfitrión es Linux y `os.replace` atómico.

## Prioridad de configuración

- `.network`: gana el primer archivo coincidente en orden lexicográfico.
  Un archivo coincidente anterior bloquea la preparación. Uno posterior
  genera un aviso. Para un mismo nombre, `/etc` prevalece sobre `/run` y
  `/usr/lib`.
- `resolved.conf.d` y `timesyncd.conf.d`: los fragmentos se procesan en orden
  lexicográfico. Las asignaciones agregan entradas a las listas y una
  asignación vacía reinicia la lista. La herramienta bloquea si el
  resultado pierde valores configurados por ONYX.

## Lo que no se toca

`/etc/fstab`, `/etc/hostname`, `/etc/hosts`, `/etc/nsswitch.conf`,
`/etc/locale.conf`, `/etc/passwd`, `/etc/group`, `/etc/shadow`,
`/etc/gshadow`, GRUB, el kernel, las particiones y el cortafuegos. KRN-010 y
KRN-012 ya cubren esos archivos y el arranque.
