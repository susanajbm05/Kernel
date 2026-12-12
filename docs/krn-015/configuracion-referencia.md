# Configuración de referencia de KRN-015

Contenido previsto para una instalación con hostname `onyx`, kernel 7.1.8 y
Mesa construido desde BLFS 13.1. Los valores entre `<>` dependen de la copia
real. La configuración de D-Bus, Udev y Logind queda en **KRN-014**; KRN-015 no
reescribe esos archivos.

## Kernel

KRN-015 no reescribe la configuración del kernel: audita
`/boot/config-<versión>` (o la ruta indicada con `--kernel-config`). Las
opciones mínimas son:

| Símbolo | Valor exigido | Función |
| --- | --- | --- |
| `CONFIG_DRM` | `y` o `m` | Subsistema DRM. |
| `CONFIG_DRM_KMS_HELPER` | `y` | Ayudante de Kernel Mode Setting. |
| `CONFIG_INPUT` | `y` o `m` | Subsistema de entrada. |
| `CONFIG_INPUT_EVDEV` | `y` o `m` | Nodos `/dev/input/event*`. |

Además debe existir al menos un controlador:

| Símbolo | Módulo | Tipo |
| --- | --- | --- |
| `CONFIG_DRM_I915` | `i915` | Intel |
| `CONFIG_DRM_AMDGPU` | `amdgpu` | AMD |
| `CONFIG_DRM_RADEON` | `radeon` | AMD antiguo |
| `CONFIG_DRM_NOUVEAU` | `nouveau` | NVIDIA |
| `CONFIG_DRM_VIRTIO_GPU` | `virtio_gpu` | Virtual |
| `CONFIG_DRM_VMWGFX` | `vmwgfx` | VirtualBox VMSVGA |
| `CONFIG_DRM_QXL` | `qxl` | Virtual |
| `CONFIG_DRM_AST` | `ast` | Servidor |
| `CONFIG_DRM_MGAG200` | `mgag200` | Servidor |
| `CONFIG_DRM_BOCHS` | `bochs` | Virtual |
| `CONFIG_DRM_CIRRUS` | `cirrus` | Virtual |
| `CONFIG_DRM_SIMPLEDRM` | `simpledrm` | Genérico/EFI |

Opciones recomendadas: `CONFIG_DRM_FBDEV_EMULATION`,
`CONFIG_FRAMEBUFFER_CONSOLE`, `CONFIG_INPUT_KEYBOARD`, `CONFIG_INPUT_MOUSE`,
`CONFIG_HID` y `CONFIG_USB_HID`. Si faltan, la herramienta solo avisa.

La configuración de referencia del kernel 7.1.8 tiene `I915`, `VIRTIO_GPU`,
`VMWGFX` y `SIMPLEDRM` en `y`; `AMDGPU`, `RADEON` y `NOUVEAU` están sin definir.
Por eso KRN-015 emite un aviso de cobertura si la copia debe funcionar en AMD o
NVIDIA.

## Acceso a dispositivos

`/etc/udev/rules.d/70-onyx-graficos.rules`:

```udev
# KRN-015 - ONYX OS
# Acceso del asiento activo a tarjetas DRM/KMS y dispositivos de entrada.
# Complementa 50-udev-default.rules, 70-uaccess.rules y 73-seat-late.rules.
# Archivo administrado por KRN-015. No editar a mano.
SUBSYSTEM=="drm", KERNEL=="card[0-9]*", TAG+="uaccess"
SUBSYSTEM=="drm", KERNEL=="renderD[0-9]*", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="event[0-9]*", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="mouse[0-9]*", TAG+="uaccess"
```

El builtin `uaccess` de systemd aplica una ACL al usuario de la sesión activa
en el asiento. La regla no fija `MODE=` ni `GROUP=` para no pisar
`50-udev-default.rules`; el acceso de la sesión depende de `systemd-logind` y de
`73-seat-late.rules`.

Reglas base que deben existir, instaladas por systemd:

| Ruta | Función |
| --- | --- |
| `/usr/lib/udev/rules.d/50-udev-default.rules` | Grupos y modos por defecto. |
| `/usr/lib/udev/rules.d/70-uaccess.rules` | Marca DRM y entrada con `uaccess`. |
| `/usr/lib/udev/rules.d/73-seat-late.rules` | Aplica la ACL `uaccess` al asiento. |

## Módulos

`/etc/modules-load.d/onyx-graficos.conf` solo se crea si el kernel construyó
como módulo algún controlador DRM/KMS o de entrada. Ejemplo con `i915` y
`vmwgfx` en `=m`:

```text
# KRN-015 - ONYX OS
# Módulos DRM/KMS y de entrada que el kernel construyó como módulos.
# Se cargan al arranque antes de que systemd-udevd atienda el hardware.
# Archivo administrado por KRN-015. No editar a mano.
i915
vmwgfx
```

Si todos los controladores están integrados (`=y`), el archivo no se crea y el
plan lo indica. Los módulos también se cargan por autodetección de udev; esta
lista fija el orden temprano y evita depender solo del hotplug.

## Mesa y bibliotecas

`construir-mesa.sh` instala, en este orden:

| Paquete | Versión de referencia | Resultado |
| --- | --- | --- |
| `libdrm` | 2.4.127 | `libdrm.so.2`. |
| `wayland` | 1.24.0 | `libwayland-server/client`. |
| `wayland-protocols` | 1.45 | Protocolos de compositor. |
| `libevdev` | 1.13.4 | `libevdev.so.2`. |
| `mtdev` | 1.1.7 | Soporte multitáctil. |
| `libinput` | 1.28.1 | `libinput.so.10`. |
| `mesa` | 25.2.5 | `libEGL`, `libGLESv2`, `libgbm`, `libGL`, DRI. |

Bibliotecas que KRN-015 exige al aplicar:

| Archivo | Paquete |
| --- | --- |
| `libdrm.so.2` | libdrm |
| `libEGL.so.1` | Mesa |
| `libGLESv2.so.2` | Mesa |
| `libgbm.so.1` | Mesa |
| `libinput.so.10` | libinput |
| `libevdev.so.2` | libevdev |

Recomendadas, no bloqueantes: `libGL.so.1` (GLX), `libglapi.so.0` y
`libvulkan.so.1`. Los controladores DRI se buscan en `/usr/lib/dri`,
`/usr/lib64/dri`, `/lib/dri` y `/lib64/dri`.

La versión de Mesa se lee de `egl.pc`, `libEGL.pc`, `gbm.pc`, `libGL.pc` o
`gl.pc` en `pkgconfig`.

## Grupos y permisos

| Grupo | Origen | Uso |
| --- | --- | --- |
| `video` | LFS 13.1, GID 12 | Acceso tradicional a `/dev/dri/card*`. |
| `input` | LFS 13.1, GID 24 | Acceso tradicional a `/dev/input/*`. |
| `render` | No lo crea LFS 13.1 | Nodos `renderD*`; KRN-015 no lo exige. |

La herramienta exige `video` e `input`. Si `render` no existe, avisa pero no
bloquea: la sesión gráfica usa `uaccess`. Si se pasa `--usuario`, comprueba que
la cuenta exista y avisa si no pertenece a `video` o `input`.

No se modifican `/etc/passwd` ni `/etc/group`: la creación o migración de
cuentas y grupos queda fuera de esta entrega.

## Modos y propietarios

| Ruta | Modo | UID:GID |
| --- | --- | --- |
| `etc/udev/rules.d/70-onyx-graficos.rules` | `0644` | `0:0` |
| `etc/modules-load.d/onyx-graficos.conf` | `0644` | `0:0` |
| `etc/udev/rules.d` | `0755` | `0:0` |
| `etc/modules-load.d` | `0755` | `0:0` |

Los archivos nuevos se escriben con un temporal en el mismo directorio,
`fsync`, `chmod`, `chown` cuando el anfitrión es Linux y `os.replace` atómico.

## Prioridad de configuración

- Los archivos `.rules` de udev se aplican en orden lexicográfico. `70-onyx`
  se aplica antes de `70-uaccess`; ambas añaden `uaccess` y no se contradicen.
  Un archivo posterior que también fije `GROUP=`, `MODE=` o `uaccess` bloquea
  la aplicación.
- `/etc/udev/rules.d` tiene prioridad sobre `/usr/lib/udev/rules.d`.
- Los módulos de `modules-load.d` se cargan antes de que udev atienda el
  hardware; el orden dentro del archivo es el declarado.

## Lo que no se toca

`/etc/fstab`, `/etc/hostname`, `/etc/hosts`, `/etc/passwd`, `/etc/group`,
`/etc/shadow`, `/etc/gshadow`, `/boot`, GRUB, el kernel, las particiones y la
configuración de KDE. Esas capas quedan fuera del alcance de esta entrega.
