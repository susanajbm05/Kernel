# Auditoría y validación de KRN-010

La auditoría cruza el código, el [registro histórico](README.md#evidencia-del-cierre-técnico)
y la [captura offline del estado activo](evidencia-krn010.txt). Las dos
aplicaciones históricas fueron `--system-config` e
`--initialize-auth --preserve-public-auth`. La captura nueva registra el
estado observado y complementa el historial de aplicación y simulaciones.

## Evidencia offline del estado activo

| Dato | Valor |
| --- | --- |
| Fecha de la captura | `2026-12-03T04:45:07+00:00` (2 de diciembre de 2026, 22:45:07 en Tegucigalpa) |
| VM | `Onyx-KRN010` |
| VDI base informado por el equipo | `C:\Users\50497\Downloads\ONYX-LFS-KRN009.vdi` |
| VDI diferencial activo informado por el equipo | `e229c8cc-500f-45b3-9ab5-4d1db8486c00` |
| Instantáneas informadas por el equipo | `Base-KRN009`, `Pre-Aplicacion-KRN010`, `Post-SystemConfig-KRN010` |
| Volumen y montaje | `/dev/sda1`, ext4, `/mnt/onyx`, opciones `ro,relatime,norecovery` |
| UUID del sistema de archivos | `35aff4c3-b09a-4f70-ba0c-ee1608655e6d` |
| PARTUUID y tamaño de bloque | `dab3c6e7-0516-43c4-a678-85680a959bf7`, 4096 bytes |
| Archivos verificados, todos `root:root` | `0644` para `fstab`, `hostname`, `hosts`, `nsswitch.conf` y `locale.conf`. `0600` para `shadow` y `gshadow`. |
| Comprobación de cuentas | `pwck -r` y `grpck -r` devolvieron código `0`. |
| systemd e init | La captura registra `systemd=0` en la comprobación de presencia y el enlace `/sbin/init → ../lib/systemd/systemd`. |
| Locale declarado | `LANG=es_HN.UTF-8` en `locale.conf`. |
| Locale compilado y probado offline | Dentro del chroot de LFS, `locale -a` listó `es_HN.utf8`. Al ejecutar `locale` con `env -i` y `LANG=es_HN.UTF-8`, las doce categorías `LC_*` usaron ese locale, `LC_ALL` quedó vacío y no se reportaron advertencias. El montaje permaneció en solo lectura con `norecovery`. |

SHA-256 de archivos completos, transcritos de la captura.

| Archivo | SHA-256 |
| --- | --- |
| `/mnt/onyx/etc/passwd` | `caede135f9ca7ec1f62392f6f61ab03a3f4c2f95edf7c7dc0e9fe072d9218e40` |
| `/mnt/onyx/etc/group` | `300b46a7d633c4d98844597e197a0a11b40ab43bff499746ef2b4f8b35d8bddd` |
| `/mnt/onyx/etc/shadow` | `c260d422a04eca3357be86c93a445c04b5142f0836296c075c318db66818fb3c` |
| `/mnt/onyx/etc/gshadow` | `4226c54512faf05bd63af664d2d82ef3925617f8e82901e6c3ab4a1727aaa710` |

La captura aporta cuatro hashes de cuentas. La comparación con respaldos de
`passwd` y `group`, los hashes de los cuatro archivos de sistema y las
simulaciones sin cambios siguen respaldados por el reporte histórico.
La captura nueva no incluye esas salidas.

## Requisitos y estado

| Requisito | Estado | Evidencia y comprobación pendiente |
| --- | --- | --- |
| systemd e init | Parcialmente validado | Presencia del binario y destino del enlace confirmados offline. El plan general comprueba estáticamente el destino y las unidades requeridas. Las dos fases aplicadas no configuran systemd. Faltan PID 1, objetivo efectivo y unidades al arrancar. |
| Usuarios y grupos | Parcialmente validado | La captura incluye hashes de `passwd` y `group`, y las comprobaciones offline de coherencia dieron código 0. La conservación frente a respaldos fue reportada en la sesión anterior. Falta comprobar NSS de cuentas y grupos y el acceso de la cuenta prevista. |
| shadow y gshadow | Validado offline | Presencia, propietario `root:root`, modo `0600`, hashes y coherencia estática confirmados. El inicio de sesión queda pendiente. |
| fstab | Implementado y presente offline | El código genera o conserva la entrada compatible y el historial reporta su aplicación. La captura confirma presencia y metadatos. Falta contrastar el contenido y los montajes efectivos. |
| Hostname | Implementado y presente offline | El historial reporta `onyx` y la captura confirma el archivo. Falta confirmar el nombre efectivo. |
| hosts y nsswitch.conf | Implementados y presentes offline | El historial reporta la aplicación y la captura confirma los archivos. Falta comprobar los módulos requeridos en el estado activo y la resolución efectiva. |
| es_HN.UTF-8 | Validado offline en chroot | Se confirmó la declaración, la disponibilidad del locale compilado y su uso en las doce categorías al fijar `LANG` en un entorno limpio. Falta comprobar que una sesión normal de Onyx herede y use ese locale tras el arranque. |
| Generar locales, instalar o habilitar unidades, preparar credenciales o restaurar instantáneas | Fuera del alcance de esta corrección | La revisión documenta los componentes y su validación. |

## Estado de las observaciones

| Frente de revisión | Estado |
| --- | --- |
| Prueba dependiente del punto de montaje | Corregida. El caso de identidad simula `Path.stat()` y `Path.is_dir()`. La suite pasó 27 de 27 en Ubuntu WSL. |
| Lanzadores dependientes de una máquina | Corregido. Los valores del volumen y el hostname se pasan explícitamente. La aplicación conserva las comprobaciones y requiere autorización explícita e interactiva. |
| Cobertura de los requisitos de KRN-010 | Auditada. El locale compilado y su uso en chroot quedaron verificados. La comprobación offline de systemd e init establece presencia y destino del enlace. Las pruebas de arranque se indican abajo. |
| Discrepancia del volumen | Los archivos están presentes en el estado activo. Sigue pendiente identificar la instantánea o copia que examinó el revisor y explicar la diferencia. |
| Evidencias reproducibles | Captura offline incorporada y cotejada con los cuatro SHA-256. Se documentaron por separado el historial de aplicación, la recaptura y las comprobaciones funcionales pendientes. |

## Comparar estados sin escribir en LFS

El estado activo de `Onyx-KRN010` contiene los archivos que el revisor
encontró ausentes. Sigue abierta la procedencia de aquel resultado de cinco
ausencias y siete puntos por revisar. No se ha demostrado qué instantánea o
copia examinó el revisor ni la causa de la discrepancia. Para atribuirla,
obtén su salida completa y vincúlala con la fecha, el montaje y la cadena
de medios. El UUID de ext4 puede repetirse en copias de la misma instalación.

1. Desde el anfitrión, con la VM apagada, captura en un directorio externo al
   VDI la fecha con zona horaria, las versiones y el inventario. Identifica
   `Base-KRN009`, `Pre-Aplicacion-KRN010`, `Post-SystemConfig-KRN010` y el
   medio diferencial activo, que puede contener cambios posteriores. Registra
   UUID de medio, UUID de padre, ruta, controlador y puerto. Usa la salida
   detallada de cada instantánea para vincularla con su medio correspondiente.

   ```text
   VBoxManage --version
   VBoxManage showvminfo "NOMBRE_VM" --machinereadable
   VBoxManage snapshot "NOMBRE_VM" list --details
   VBoxManage snapshot "NOMBRE_VM" showvminfo "UUID_INSTANTANEA"
   VBoxManage list hdds
   VBoxManage showmediuminfo disk "UUID_MEDIO"
   ```

   [Manual de VBoxManage](https://download.virtualbox.org/virtualbox/7.1.10/UserManual.pdf#page=202)

2. Inspecciona una copia independiente y verificada de cada estado, obtenida a
   partir del medio correspondiente y su cadena completa de padres. Conserva
   el vínculo entre copia y origen, y sus SHA-256 cuando estén disponibles.
   Si un estado no tiene una copia verificable, déjalo pendiente. No restaures
   instantáneas ni arranques la VM original para identificarlas. Adjunta una
   sola copia por sesión a Ubuntu Live con acceso de bloque de solo lectura
   y sin automontaje. Un sello de tiempo o el nombre del VDI no basta para
   atribuir el estado.

3. En Ubuntu Live, asigna las variables tras identificar la copia con
   `lsblk`. Usa una raíz vacía del anfitrión y comprueba que el dispositivo
   no se montó automáticamente. Continúa solo si `blockdev` devuelve `1`,
   el UUID y tipo coinciden y el montaje resultante es exacto, ext4,
   `ro,noload` (puede mostrar `norecovery`), sin submontajes. Evita el
   replay del journal incluso si el estado tiene transacciones pendientes.

   ```bash
   lsblk -o NAME,PATH,MAJ:MIN,SIZE,RO,FSTYPE,UUID,MOUNTPOINTS,SERIAL
   sudo blockdev --getro "$LFS_DEVICE"
   sudo blkid -p -o export -- "$LFS_DEVICE"
   sudo mount -t ext4 -o ro,noload,nodev,nosuid,noexec -- "$LFS_DEVICE" "$LFS_ROOT"
   findmnt -R --mountpoint "$LFS_ROOT" -o TARGET,SOURCE,MAJ:MIN,FSTYPE,FSROOT,VFS-OPTIONS,FS-OPTIONS
   ```

4. Guarda fecha, revisión del repositorio (`git rev-parse HEAD`), identidad
   del medio y salidas con sus códigos fuera del volumen. Ejecuta el diagnóstico
   y los tres lanzadores de simulación del README. El plan general inspecciona
   systemd y el archivo de locales. Cuenta y conserva los mensajes de ausencia
   y revisión completos. Registra presencia, ruta, tipo, propietario numérico,
   modo y SHA-256 de `fstab`, `hostname`, `hosts`, `nsswitch.conf`,
   `passwd`, `group`, `shadow`, `gshadow` y `locale.conf`. Comprueba
   primero que `etc` y cada archivo sean directos. Registra enlaces como
   tales sin seguirlos y restringe el acceso a los hashes, manifiestos y
   salidas de autenticación. No publiques el contenido ni copias de las bases
   protegidas. Estas órdenes se ejecutan desde una consola o script Bash en Live.

   ```bash
   sudo bash scripts/krn-010/diagnostico-lfs.sh "$LFS_ROOT"
   printf 'diagnostico=%s\n' "$?"
   if [[ -d $LFS_ROOT/etc && ! -L $LFS_ROOT/etc ]]; then
       for nombre in fstab hostname hosts nsswitch.conf passwd group shadow gshadow locale.conf; do
           archivo=$LFS_ROOT/etc/$nombre
           sudo stat -c '%n %F %u:%g %a %h' -- "$archivo"
           if sudo test ! -L "$archivo" && sudo test -f "$archivo"; then
               sudo sha256sum -- "$archivo"
           fi
       done
   fi
   ```

   Si `etc` y las bases de cuentas ya se verificaron como directas y completas,
   ejecuta las herramientas de Ubuntu Live en modo de lectura sobre esa raíz.
   Registra la implementación y versión de Shadow de Live, la salida y ambos
   códigos. Clasifica como inconcluso cualquier fallo de ejecución o de
   compatibilidad. Si se necesita el resultado con los binarios de Onyx, usa
   una copia de validación independiente y un chroot autorizado.

   ```bash
   sudo pwck -r -R "$LFS_ROOT"; printf 'pwck=%s\n' "$?"
   sudo grpck -r -R "$LFS_ROOT"; printf 'grpck=%s\n' "$?"
   sudo umount -- "$LFS_ROOT"
   ```

   [Opciones de comprobación de Shadow](https://github.com/shadow-maint/shadow/blob/master/src/pwck.c)

5. Compara por ruta los estados y sus permisos y hashes. Si existen manifiestos
   autenticados, contrasta sus hashes contra los archivos actuales y sus
   copias correspondientes. Conserva el resultado de ambas simulaciones
   específicas y los códigos de Shadow. Una discrepancia queda atribuida
   cuando las salidas originales o recapturadas se vinculan con dos estados
   identificados y la comparación reproduce las diferencias por archivo.

## Validación posterior al arranque

Pendiente. Arranca una copia apta para pruebas con autorización separada,
porque el arranque puede escribir el journal y otros archivos. Captura hora,
identidad del medio y salidas con códigos por un canal externo.

```bash
ps -p 1 -o pid=,comm=,args=
readlink -f /proc/1/exe
systemctl get-default
systemctl is-system-running
systemctl --failed
systemctl status systemd-journald.service systemd-udevd.service getty@tty1.service
findmnt --mountpoint / -o TARGET,SOURCE,FSTYPE,UUID,VFS-OPTIONS,FS-OPTIONS
hostnamectl --static
hostname
getent hosts localhost
getent ahostsv4 "$(hostname)"
getent passwd "$CUENTA"
id "$CUENTA"
getent group "$(id -gn "$CUENTA")"
locale -a
locale
locale charmap
LC_ALL=es_HN.UTF-8 locale -k LC_TIME
```

Contrasta PID 1 con el binario systemd, el objetivo con las unidades activas,
la raíz con el UUID de `fstab`, el hostname con `/etc/hostname` y su resolución
IPv4 con `/etc/hosts`. Para locale, busca `es_HN.utf8` o su grafía equivalente,
comprueba que la sesión herede `LANG=es_HN.UTF-8` y que use UTF-8 y datos de
`LC_TIME` sin errores. Ejecuta las comprobaciones de locale en la sesión de
la cuenta prevista. Prueba el inicio de sesión desde la consola con una cuenta
ya provisionada y autorizada, comprueba `id`, `HOME` y la salida de sesión.
Registra cuenta y resultado sin registrar credenciales. Si todas las cuentas
están bloqueadas, el inicio de sesión queda pendiente.
