# Servicios systemd de KRN-015

Esta nota documenta las unidades y mecanismos que gobiernan los dispositivos
gráficos y de entrada en ONYX OS. Se contrastó con **systemd 261.2**, la versión
registrada para la base LFS 13.1-systemd, y con los capítulos 9.2 y 9.10 del
libro. La configuración base de D-Bus, Udev y Logind pertenece a **KRN-014**;
aquí solo se detalla lo necesario para gráficos y entrada.

## Resumen de unidades

| Unidad | Binario | Activación | Función en ONYX |
| --- | --- | --- | --- |
| `systemd-udevd.service` | `/usr/lib/systemd/systemd-udevd` | Sin `[Install]`; se activa por los sockets de udev y por `sysinit.target`. | Gestiona eventos de hardware, crea nodos y aplica reglas. |
| `systemd-logind.service` | `/usr/lib/systemd/systemd-logind` | Sin `[Install]`; se activa por D-Bus (`org.freedesktop.login1`). | Sesiones, asientos, inhibición y ACL `uaccess`. |
| `systemd-udevd-control.socket` | socket | `WantedBy=sockets.target` | Cola de control de udev. |
| `systemd-udevd-kernel.socket` | socket | `WantedBy=sockets.target` | Cola de eventos del kernel. |

LFS no crea enlaces `*.wants` para estas unidades porque no tienen `[Install]`.
No ejecutes `systemctl enable systemd-udevd.service` ni
`systemctl enable systemd-logind.service`: se activan por socket y D-Bus.

## Cadena de acceso a dispositivos

1. El kernel registra `card0`, `renderD128`, `event*` y `mouse*`.
2. `systemd-udevd` recibe el evento y aplica las reglas en orden lexicográfico.
3. `50-udev-default.rules` asigna grupos y modos base.
4. `70-onyx-graficos.rules` refuerza `uaccess` para `card*`, `renderD*`,
   `event*` y `mouse*`.
5. `70-uaccess.rules` marca DRM e entrada con `TAG+="uaccess"`; refuerza el
   mismo resultado que la regla anterior.
6. `73-seat-late.rules` ejecuta el builtin `uaccess`, que pide a logind una ACL
   para el usuario de la sesión activa.
7. `systemd-logind` mantiene el asiento y actualiza la ACL al cambiar de
   sesión o de usuario.

La regla de KRN-015 no fija `MODE=` ni `GROUP=`. Así no pisa los permisos
tradicionales de `video` e `input` y deja que logind haga la concesión fina.

## Orden y prioridad

| Ruta | Prioridad |
| --- | --- |
| `/etc/udev/rules.d` | Mayor; se aplica antes que `/usr/lib`. |
| `/run/udev/rules.d` | Segunda. |
| `/usr/lib/udev/rules.d` | Base del sistema. |

Dentro de cada directorio, el orden es lexicográfico. `70-onyx-graficos.rules`
se aplica después de `50-udev-default.rules` y antes de `70-uaccess.rules` y
`73-seat-late.rules`. Un archivo posterior que fije `GROUP=`, `MODE=` o
`uaccess` para DRM o entrada bloquea la aplicación.

## Módulos

`/etc/modules-load.d/onyx-graficos.conf` se procesa por
`systemd-modules-load.service` durante `sysinit.target`, antes de que udev
atienda el hardware. Solo contiene módulos que el kernel construyó como `=m`.
Si todos los controladores están integrados, el archivo no existe.

## Comandos de inspección

```bash
systemctl status systemd-udevd.service systemd-logind.service
systemctl cat systemd-udevd.service systemd-logind.service
systemctl list-dependencies --all systemd-udevd.service
udevadm info --query=property --name=/dev/dri/card0
udevadm info --query=property --name=/dev/input/event0
udevadm test /sys/class/drm/card0 2>&1 | tail -n 40
getfacl -p /dev/dri/card0
getfacl -p /dev/input/event0
loginctl list-sessions
loginctl seat-status
loginctl show-session "$XDG_SESSION_ID" -p Active -p Seat -p Type
libinput list-devices
```

## Fallos típicos

| Síntoma | Causa probable | Comprobación |
| --- | --- | --- |
| No existe `/dev/dri` | El kernel no cargó el controlador o no hay KMS. | `dmesg | grep -i drm`; `lsmod`; revisar `config-7.1.8`. |
| `/dev/dri/card0` sin ACL para el usuario | logind no está activo o la sesión no está en un asiento. | `systemctl status systemd-logind`; `loginctl seat-status`. |
| `eglinfo` falla con "failed to initialize" | Falta Mesa, GBM o el controlador DRI. | `ldconfig -p`; `ls /usr/lib/dri`; revisar el log de Mesa. |
| No hay `/dev/input/event*` | Falta `CONFIG_INPUT_EVDEV` o udev no procesó el dispositivo. | `udevadm info`; `dmesg`; revisar el kernel. |
| `libinput list-devices` no ve el teclado | El dispositivo no tiene `ID_INPUT` o no hay permisos. | `udevadm info`; ejecutar como root. |
| La sesión gráfica no arranca en Wayland | Falta un controlador DRM/KMS o Mesa no soporta la GPU. | `dmesg`; `eglinfo`; `loginctl seat-status`. |
| Un archivo `.rules` posterior pisa la regla | Otra entrega o paquete BLFS añadió reglas. | `find /etc/udev/rules.d /usr/lib/udev/rules.d -name '*.rules'`. |

## Referencias

- LFS 13.1-systemd, [9.2 General Network Configuration](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter09/network.html).
- LFS 13.1-systemd, [9.10 Systemd Usage and Configuration](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter09/systemd-custom.html).
- systemd 261.2, unidades `systemd-udevd.service`, `systemd-logind.service` y
  reglas `50-udev-default.rules`, `70-uaccess.rules`, `73-seat-late.rules`.
- `udev(7)`, `systemd-udevd.service(8)`, `systemd-logind.service(8)`,
  `logind.conf(5)`, `modules-load.d(5)`, `libinput(4)`.
