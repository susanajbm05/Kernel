# Servicios systemd de KRN-013

Esta nota documenta las unidades que habilitan red, DNS, tiempo y
administración en ONYX OS. Se contrastó con **systemd 261.2**, la versión
registrada para la base LFS 13.1-systemd, y con los capítulos 8.77, 9.2 y 9.5
del libro.

## Resumen de unidades

| Unidad | Binario | `[Install]` / activación | Función en ONYX |
| --- | --- | --- | --- |
| `systemd-networkd.service` | `/usr/lib/systemd/systemd-networkd` | `WantedBy=multi-user.target`; `Also=systemd-networkd.socket`, sockets varlink/metrics/resolve-hook, `systemd-network-generator.service`, `systemd-networkd-wait-online.service`; alias D-Bus `org.freedesktop.network1`. | Configura enlaces, DHCP, direcciones y rutas. |
| `systemd-networkd.socket` | socket | `WantedBy=sockets.target` | Activa networkd y expone su API. |
| `systemd-network-generator.service` | `/usr/lib/systemd/systemd-network-generator` | `WantedBy=sysinit.target` | Genera configuración de red desde el kernel/initrd. |
| `systemd-networkd-wait-online.service` | `/usr/lib/systemd/systemd-networkd-wait-online` | `WantedBy=network-online.target` | Espera a que la red esté disponible si algo requiere `network-online.target`. |
| `systemd-resolved.service` | `/usr/lib/systemd/systemd-resolved` | `WantedBy=sysinit.target`; `Also=systemd-resolved-varlink.socket`, `systemd-resolved-monitor.socket`; alias D-Bus `org.freedesktop.resolve1`. | Resolución DNS, caché y stub en `127.0.0.53`. |
| `systemd-timesyncd.service` | `/usr/lib/systemd/systemd-timesyncd` | `WantedBy=sysinit.target`; alias D-Bus `org.freedesktop.timesync1`. | Cliente SNTP; ajusta el reloj del sistema. |
| `systemd-logind.service` | `/usr/lib/systemd/systemd-logind` | Sin `[Install]`: se activa por D-Bus (`org.freedesktop.login1`) y por sesiones. | Sesiones, asientos, inhibición y apagado. |
| `systemd-journald.service` | `/usr/lib/systemd/systemd-journald` | Sin `[Install]`: se activa por sockets (`systemd-journald.socket`, `dev-log.socket`). | Registro binario del sistema; KRN-013 fija `Storage=persistent` y `/var/log/journal`. |
| `systemd-timedated.service` | `/usr/lib/systemd/systemd-timedated` | Sin `[Install]`: D-Bus `org.freedesktop.timedate1`. | Backend de `timedatectl`. |
| `systemd-hostnamed.service` | `/usr/lib/systemd/systemd-hostnamed` | Sin `[Install]`: D-Bus `org.freedesktop.hostname1`. | Backend de `hostnamectl`. |
| `systemd-localed.service` | `/usr/lib/systemd/systemd-localed` | Sin `[Install]`: D-Bus `org.freedesktop.locale1`. | Backend de `localectl`. |
| `dbus.socket` / `dbus.service` | `/usr/bin/dbus-daemon` | Socket y servicio de D-Bus. | Transporte de los servicios de administración. |

LFS ejecuta `systemctl preset-all` al instalar systemd, y el preset de upstream
habilita `systemd-networkd`, `systemd-resolved`, `systemd-timesyncd`,
`systemd-network-generator` y `systemd-networkd-wait-online`. KRN-013 no
sustituye ese mecanismo: verifica los enlaces y crea los que falten con la
misma semántica de `systemctl enable`, incluidos `Also` y `Alias`.

## Qué habilita exactamente KRN-013

- `multi-user.target.wants/systemd-networkd.service`
- `sockets.target.wants/systemd-networkd.socket`
- `sockets.target.wants/systemd-networkd-varlink.socket`
- `sockets.target.wants/systemd-networkd-varlink-metrics.socket`
- `sockets.target.wants/systemd-networkd-resolve-hook.socket`
- `sysinit.target.wants/systemd-network-generator.service`
- `network-online.target.wants/systemd-networkd-wait-online.service`
- `sysinit.target.wants/systemd-resolved.service`
- `sockets.target.wants/systemd-resolved-varlink.socket`
- `sockets.target.wants/systemd-resolved-monitor.socket`
- `sysinit.target.wants/systemd-timesyncd.service`
- `sockets.target.wants/dbus.socket` si D-Bus está instalado
- Alias D-Bus de networkd, resolved y timesyncd en `/etc/systemd/system/`.

No crea enlaces para `systemd-logind`, `systemd-journald`, `timedated`,
`hostnamed` o `localed` porque sus unidades no tienen `[Install]`; se activan
por D-Bus o por socket. Un `systemctl enable` manual sobre ellas no es el
mecanismo correcto.

## Cadena de arranque

1. systemd monta `/run` y activa los sockets básicos.
2. `systemd-journald.socket` arranca journald; si existe `/var/log/journal`,
   escribe ahí; si no, en `/run/log/journal`.
3. `sysinit.target` alcanza `systemd-resolved`, `systemd-timesyncd` y el
   generador de red.
4. `systemd-networkd` aplica
   `/etc/systemd/network/10-onyx-dhcp.network`, obtiene la concesión DHCP y
   publica direcciones, rutas y DNS.
5. `systemd-resolved` recibe los DNS del enlace, mantiene la caché y sirve el
   stub `127.0.0.53`; `/etc/resolv.conf` apunta a
   `/run/systemd/resolve/stub-resolv.conf`.
6. `systemd-timesyncd` consulta los servidores NTP y marca
   `NTPSynchronized=yes` cuando logra sincronizar.
7. Al iniciar sesión o usar `loginctl`, D-Bus activa `systemd-logind`.
8. `timedatectl`, `hostnamectl` y `localectl` activan sus servicios D-Bus bajo
   demanda.

## Comandos de inspección

```bash
systemctl cat systemd-networkd.service
systemctl show -p WantedBy,RequiredBy,After,Before,UnitFileState systemd-networkd.service
systemctl list-dependencies --all systemd-networkd.service
systemctl is-enabled systemd-networkd.service systemd-resolved.service systemd-timesyncd.service
systemctl is-active systemd-networkd.service systemd-resolved.service systemd-timesyncd.service
systemctl status systemd-networkd.service systemd-resolved.service systemd-timesyncd.service
journalctl -b -u systemd-networkd.service -u systemd-resolved.service -u systemd-timesyncd.service
networkctl list
networkctl status
resolvectl status
timedatectl
timedatectl timesync-status
loginctl list-sessions
journalctl --disk-usage
```

## Fallos típicos

| Síntoma | Causa probable | Comprobación |
| --- | --- | --- |
| `systemd-networkd` activo pero sin dirección | `[Match]` no coincide con la interfaz, o el `.network` no está en `/etc/systemd/network`. | `networkctl status`; `ip link`; `journalctl -u systemd-networkd`. |
| `State: degraded` en un enlace | DHCP sin concesión, cable o NAT de la VM. | `networkctl status <iface>`; revisar `DHCPv4 Client`. |
| `/etc/resolv.conf` sin destino | systemd-resolved aún no ha creado `/run/systemd/resolve/stub-resolv.conf` o no está activo. | `systemctl status systemd-resolved`; `ls -l /etc/resolv.conf`. |
| `resolvectl query` falla pero `ping` a IP funciona | DNS no recibido por DHCP o bloqueado; NSS sin `resolve`. | `resolvectl status`; `getent hosts`; `/etc/nsswitch.conf`. |
| `NTPSynchronized=no` | UDP 123 bloqueado, sin ruta o servidores inaccesibles. | `timedatectl timesync-status`; `journalctl -u systemd-timesyncd`. |
| `timedatectl` falla | D-Bus o `systemd-timedated` ausente. | `systemctl status dbus.socket systemd-timedated`. |
| Journal solo en `/run` | `/var/log/journal` ausente o sin permisos. | `journalctl --disk-usage`; `stat /var/log/journal`. |
| `loginctl` sin sesiones | No hay sesión iniciada o logind no está activo. | `systemctl status systemd-logind`; `loginctl`. |

## Referencias

- LFS 13.1-systemd, [9.2 General Network Configuration](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter09/network.html).
- LFS 13.1-systemd, [9.5 Configuring the System Clock](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter09/clock.html).
- LFS 13.1-systemd, [9.10 Systemd Usage and Configuration](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter09/systemd-custom.html).
- systemd 261.2, unidades `systemd-networkd.service`, `systemd-resolved.service`, `systemd-timesyncd.service` y `systemd-logind.service`.
- `systemd.network(5)`, `systemd-resolved.service(8)`, `systemd-timesyncd.service(8)`, `systemd-logind.service(8)`, `journald.conf(5)`.
