# Auditoría y validación de KRN-010

Las aplicaciones históricas fueron `--system-config` e
`--initialize-auth --preserve-public-auth`. El [historial de aplicación](README.md#evidencia-del-cierre-técnico)
documenta esas fases y sus simulaciones.

## Validación de cuentas de servicio

La suite vigente en Ubuntu WSL aprobó **90 de 90** pruebas en raíces
temporales. Los ocho scripts pasaron `bash -n` en Git Bash. El grafo
offline parte de `default.target` y comprueba dependencias y activación
por eventos conocidas. Los generadores, condiciones de hardware,
activadores externos y el estado efectivo del arranque requieren
comprobación en el destino.
Para aceptar la corrección en LFS 13.1-systemd real, comprobar primero
el diagnóstico y la simulación. Revisar el UID y el GID primario de cada
cuenta requerida junto al nombre y GID de su grupo privado. Comparar los
resultados con `referencia-lfs.json` y comprobar la coherencia de
`shadow` y `gshadow` sin divulgar registros protegidos. Si aparece un
conflicto, resolverlo mediante revisión manual antes de aplicar.

La segunda simulación debe quedar sin cambios tras un alta autorizada.
La evidencia de esta corrección sobre la instalación real sigue pendiente.
Los resultados de laboratorio y los históricos constan en
[resultados-pruebas.md](resultados-pruebas.md).

## Migración controlada en el clon

El equipo confirmó en el clon la corrección del grafo y reportó
`usb 14 -> 100`, `input 16 -> 24`, `kvm 17 -> 61` y
`render 18 -> 101`. El cambio deja libres los GID 14, 16 y 18 para
`clock`, `adm` y `messagebus`. El GID 23 queda reservado para
`systemd-journal`. La migración preserva grupos, membresías y UID.
Las altas de identidades se tramitan mediante `--service-accounts`.

La comprobación recorre el volumen ext4 sin seguir enlaces en el
inventario de propietarios y ACL POSIX. Para configuración inspecciona
fragmentos sysusers, tmpfiles, reglas udev, unidades y drop-ins systemd,
NSS, subgid y configuraciones de montaje y cuentas seleccionadas.
Bloquea reservas o referencias numéricas incompatibles, incluso en
fragmentos redundantes. Revisar adicionalmente dependencias externas,
configuraciones de aplicaciones fuera de esas rutas y otros volúmenes
antes de confirmar que el clon está aislado.

### Acreditación de la versión

La lista oficial de LFS 13.1-systemd contiene systemd 261.2, GCC 16.2.0,
Bash 5.3, Glibc 2.44 y Binutils 2.47. Bash 5.3.0 corresponde a la base
5.3. El sufijo `20260726` de Binutils requiere contrastar el archivo fuente,
los checksums y el registro de compilación e instalación de la copia.
`/sources/wget-list` evidencia el conjunto de fuentes previsto.
[Lista oficial de paquetes](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter03/packages.html)

Inspeccionar los campos reales de identificación. Se necesita una declaración
original y verificable vinculada con el clon: `ID=lfs` con
`VERSION=13.1-systemd` o `VERSION_ID=13.1-systemd` en `os-release`, o
la declaración original equivalente de `lsb-release` o `lfs-release`.
Comprobar `/sbin/init` y la ausencia de contradicciones. Si solo consta
el nombre Linux From Scratch, conservar el bloqueo y recuperar la
evidencia original de la construcción. No crear un marcador artificial.
[Metadatos oficiales de identificación](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter11/theend.html)

El equipo reportó `/boot` vacío y ausencia de módulos bajo
`/usr/lib/modules`. Confirmar si corresponde montar una partición de
arranque separada y si hay un kernel disponible por otra vía. Hasta
entonces se considera un impedimento potencial de arranque. El kernel
y sus módulos corresponden a otra etapa.

### Comandos para el clon autorizado

Desde Ubuntu Live, con el original desconectado, sustituir los tres
valores por el dispositivo del clon, su punto de montaje y la ruta
absoluta del repositorio publicado. Mantener el clon sin otros escritores.

```bash
LFS_DEVICE=/dev/REEMPLAZAR_PARTICION_DEL_CLON
LFS_ROOT=/mnt/onyx-ensayo
REPO=/ruta/absoluta/Kernel
sudo lsblk -o NAME,TYPE,SIZE,FSTYPE,UUID,MOUNTPOINTS
sudo blkid -p -- "$LFS_DEVICE"
LFS_UUID=$(sudo blkid -p -s UUID -o value -- "$LFS_DEVICE")
PLAN_DIR=$(sudo mktemp -d /var/tmp/krn010-gid.XXXXXXXX)
PLAN="$PLAN_DIR/plan.json"
sudo install -d -m 0755 -- "$LFS_ROOT"
sudo mount -t ext4 -o ro,noload -- "$LFS_DEVICE" "$LFS_ROOT"
sudo python3 -I -B "$REPO/scripts/krn-010/migrar_gid.py" --dry-run \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" --plan "$PLAN"
```

Solo si el dry-run termina con código 0, se acredita la versión y se
autoriza la escritura sobre ese clon, ejecutar:

```bash
sudo umount -- "$LFS_ROOT" &&
sudo mount -t ext4 -o rw -- "$LFS_DEVICE" "$LFS_ROOT" &&
sudo python3 -I -B "$REPO/scripts/krn-010/migrar_gid.py" --apply \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" --plan "$PLAN"
```

El mensaje de confirmación solicita `MIGRAR GID <UUID>`. Conservar el
respaldo privado. Antes de aprovisionar cuentas, volver a montar en
`ro,noload` y repetir el dry-run con `--plan "$PLAN_DIR/verificacion.json"`.
Debe indicar que los GID ya están migrados y que no hay cambios.

## Diagnóstico comunicado desde el clon independiente

El equipo informó que `default.target` apunta a `graphical.target`, que
`display-manager.service` no está instalado y que `slices.target` solicita
`-.slice` y `system.slice` sin archivos propios. Las regresiones en WSL
confirmaron una advertencia por el servicio opcional y resolución
implícita de ambas slices. El código también reconoce `init.scope` y
`-.mount`, sintetizadas por el gestor de systemd. Las unidades de
dispositivo u otras unidades dependientes del estado de ejecución
siguen requiriendo evidencia cuando no se pueden resolver offline.

El equipo confirmó que los tres bloqueos del grafo desaparecieron. La
migración y la identificación de la versión LFS siguen pendientes.

## Ensayo en una copia modificable autorizada

**Registro histórico del inventario previo a la evidencia del equipo.**
La consulta de VirtualBox 7.2.8 identificó `Onyx-KRN010` apagada con
el disco diferencial `e229c8cc-500f-45b3-9ab5-4d1db8486c00` adjunto, cuya
cadena deriva de `70829b36-67ba-4ddd-a0ed-d49ac4818770`.
Solo se consultaron metadatos. Ese diferencial pertenece a la VM de
revisión y quedará intacto. Falta autorizar expresamente qué estado se
usará de origen, la ruta de destino nueva, la VM desechable y el alcance
de escritura.

Una vez aprobados, con todas las VM que usan esa cadena apagadas,
verificar el origen con `VBoxManage showmediuminfo disk <UUID-origen>` y
`VBoxManage showvminfo Onyx-KRN010 --machinereadable`. Confirmar que el
destino es un archivo inexistente en un directorio aislado. Crear una
copia completa del medio seleccionado con:

```powershell
VBoxManage clonemedium <UUID-origen-autorizado> <ruta-nueva-absoluta.vdi> disk --format=VDI --variant=Standard
VBoxManage showmediuminfo disk <ruta-nueva-absoluta.vdi>
```

Registrar ruta, UUID nuevo y `Parent UUID: base`. Verificar que el
clon no esté adjunto a otra VM. Adjuntar solo el clon a una VM
desechable con Ubuntu Live. Mantener el original y los otros medios
ONYX fuera de la VM de ensayo. Un clon puede conservar el UUID ext4
del origen. Identificar dispositivo, VDI y partición mediante
`lsblk`, `blkid -p` y `findmnt`, además del inventario del hipervisor.
Montar primero con `ro,noload` en un directorio dedicado y sin
submontajes. Guardar respaldos privados fuera del clon y usar
`rw` solo sobre el clon y después de revisar los bloqueos.

1. Ejecutar diagnóstico y simulación. Conservar la versión declarada por
   `os-release` o `lfs-release`, la verificación de `/sbin/init` y, si
   existen, el registro de construcción y las versiones en
   `systemd.pc` y `libsystemd.pc`. La referencia del repositorio está en
   `referencia-lfs.json`. Una versión de componente complementa la
   identificación de la copia. La aplicación requiere una declaración
   coherente de LFS 13.1-systemd.
2. Confirmar que las cuatro bases sean archivos regulares, sin enlaces
   ni ACL inesperadas. Registrar propietarios y permisos con
   `stat -c '%U:%G %a %n'`. Los modos esperados son `0644` para
   `passwd` y `group`, y `0600` para `shadow` y `gshadow`, todos
   `root:root`. Si hay una desviación, revisar su origen y corregir
   explícitamente solo los metadatos de esos archivos en el clon.
3. Si una base protegida contiene `x`, respaldar las cuatro bases y
   mantener las copias con acceso exclusivo de root. Confirmar el
   campo previo con un respaldo confiable de la misma cuenta o grupo
   y de la misma instalación. Con autorización expresa, restaurar solo
   ese campo mediante `vipw -s` o `vigr -s` dentro del clon, que
   conservan el bloqueo de edición. Si el estado anterior se desconoce,
   detener la reparación. Mantener los registros protegidos fuera de
   GitHub y de cualquier evidencia compartida.
4. Para GID 14, 16, 18, 24 y 61, cruzar el informe con el inventario
   completo del volumen mediante `find -xdev -gid` y `getfacl -n`.
   Revisar referencias nominales y numéricas en reglas udev y unidades
   systemd, incluidos sus drop-ins. Documentar cada dependencia, el
   GID esperado y el estado de la resolución. La reasignación de un GID,
   sus propietarios o ACL requiere un plan y autorización separados.
5. Ejecutar `pwck -r -R "$LFS_ROOT"` y `grpck -r -R "$LFS_ROOT"` sobre
   el clon y guardar sus códigos y un resumen redactado. Comprobar
   que no haya duplicados o referencias inválidas, y que las cuentas
   estáticas requeridas tengan UID, GID primario, grupo y shell
   correctos. Validar directorios de ejecución tras el arranque cuando
   proceda. Repetir la simulación tras cualquier aplicación autorizada.
   Debe quedar sin cambios. Si persisten conflictos, conservarlos como
   pendientes y no dar por completada la corrección.

Se verificaron las bases sintéticas en WSL. La evidencia de aceptación
del clon real aún está pendiente.

## Verificaciones offline reportadas por el usuario

Los resultados corresponden al estado activo de `Onyx-KRN010` inspeccionado
desde Ubuntu Live. [evidencia-krn010.txt](evidencia-krn010.txt) recoge el reporte
y conserva por separado el extracto que ya figuraba en el repositorio. Los
registros originales de terminal de la validación y el inventario original
de VirtualBox siguen pendientes de adjuntar.

| Dato | Resultado reportado |
| --- | --- |
| Cadena diferencial de VirtualBox | VDI base `C:\Users\50497\Downloads\ONYX-LFS-KRN009.vdi` y VDI diferencial activo `{e229c8cc-500f-45b3-9ab5-4d1db8486c00}.vdi`. |
| Instantáneas existentes | `Base-KRN009`, `Pre-Aplicacion-KRN010`, `Post-SystemConfig-KRN010`. |
| Volumen | `/dev/sda1`, ext4, UUID `35aff4c3-b09a-4f70-ba0c-ee1608655e6d`, montado en `/mnt/onyx` con `ro,noload`. `findmnt` reportó `ro,relatime,norecovery`. |
| Presencia y permisos | `/etc/fstab`, `/etc/hostname`, `/etc/hosts`, `/etc/nsswitch.conf` y `/etc/locale.conf` presentes con modo `0644`. `/etc/shadow` y `/etc/gshadow` presentes con modo `0600`. Todos pertenecen a `root:root`. |
| Identidad local | `/etc/hostname` contiene `onyx`. `/etc/hosts` contiene localhost y `127.0.1.1 onyx`. |
| Locale | `/etc/locale.conf` declara `LANG=es_HN.UTF-8` y `locale -a` incluye `es_HN.utf8`. `chroot /mnt/onyx /usr/bin/env -i LANG=es_HN.UTF-8 /usr/bin/locale` terminó con código `0` y sin advertencias. |
| init y unidades | `/sbin/init` enlaza a `../lib/systemd/systemd`. Presentes `default.target`, `multi-user.target`, `systemd-journald.service` y `systemd-udevd.service`. |
| Coherencia de cuentas | `pwck -r` y `grpck -r` terminaron con código `0`. |
| Validación de fstab | `findmnt --verify --tab-file /mnt/onyx/etc/fstab --verbose` terminó con código `0`, sin errores ni advertencias. El UUID de la raíz se resolvió a `/dev/sda1`, de tipo ext4. |
| SHA-256 de cuentas | El usuario reportó que se calcularon durante la validación anterior. Los valores de `passwd`, `group`, `shadow` y `gshadow` se conservan en el extracto previo del repositorio. |

## Estado de las observaciones

| Frente de revisión | Estado |
| --- | --- |
| Prueba dependiente del punto de montaje | El caso de identidad simula `Path.stat()` y `Path.is_dir()`. |
| Lanzadores dependientes de una máquina | Los puntos de entrada delegan en el lanzador común y reciben explícitamente los datos del volumen y, cuando corresponde, el hostname. La aplicación exige `--apply` y una terminal interactiva. |
| Discrepancia del volumen | El usuario reportó la presencia de los archivos en el estado activo. Sigue pendiente identificar la instantánea o copia que examinó el revisor y explicar la diferencia. |
| Registros reproducibles | Se conserva el extracto previo. Está pendiente adjuntar las salidas originales, incluidos los comandos y códigos de salida, los SHA-256 de la validación anterior y la identificación de la cadena de medios. |

## Comparar estados sin escribir en LFS

Según el reporte, el estado activo de `Onyx-KRN010` contiene los archivos que el revisor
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

## KRN-012 — Validación pendiente tras el arranque

El arranque de LFS y las comprobaciones de systemd como PID 1, las
dependencias operativas de servicios y el inicio de sesión están pendientes.
Arranca una copia apta para pruebas con autorización separada,
porque el arranque puede escribir el journal y otros archivos. Captura hora,
identidad del medio y salidas con códigos por un canal externo.

```bash
ps -p 1 -o pid=,comm=,args=
readlink -f /proc/1/exe
systemctl get-default
systemctl is-system-running
systemctl --failed
systemctl list-dependencies --all default.target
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

Contrasta PID 1 con el binario systemd, el objetivo con las unidades activas
y sus dependencias efectivas. Contrasta la raíz con el UUID de `fstab`, el hostname con `/etc/hostname` y su resolución
IPv4 con `/etc/hosts`. Para locale, busca `es_HN.utf8` o su grafía equivalente,
comprueba que la sesión herede `LANG=es_HN.UTF-8` y que use UTF-8 y datos de
`LC_TIME` sin errores. Ejecuta las comprobaciones de locale en la sesión de
la cuenta prevista. Prueba el inicio de sesión desde la consola con una cuenta
ya provisionada y autorizada, comprueba `id`, `HOME` y la salida de sesión.
Registra cuenta y resultado sin registrar credenciales. Si todas las cuentas
están bloqueadas, el inicio de sesión queda pendiente.


## Observaciones del supervisor sobre consola

El diagnóstico anterior terminaba al faltar /etc/lfs-release. La inspección
de solo lectura ahora informa la evidencia que falta y continúa. Las fuentes
de identificación protegidas y el enlace de init se revalidan antes de escribir.
Los metadatos de systemd.pc y el Build ID ELF sirven para cotejar el paquete
instalado con registros de compilación. Ninguno identifica por sí solo la
edición de LFS. El registro histórico de Meson de KRN-009 identifica systemd
261.2 y señala que no encontró PAM. Ese registro no acredita cómo se enlazó
login en la copia de Kiara ni el estado de sus servicios.

| Componente | Evaluación para la primera consola |
| --- | --- |
| systemd, objetivo de arranque e instancia Getty | Imprescindibles en esta ruta. Verificar que el objetivo alcanza getty@tty1.service y que el comando efectivo ejecuta agetty. La instancia puede usar getty@.service y sus drop-ins. |
| agetty, login de Shadow, shell y bibliotecas | Imprescindibles para el acceso autenticado. Revisar el intérprete ELF, bibliotecas directas y transitivas, el perfil de login si usa PAM, la cuenta y su hogar. |
| systemd-user-sessions.service | Gestiona /run/nologin durante el arranque y apagado para el flujo de pam_nologin. Getty upstream establece After, que solo ordena. Revisar si algún objetivo o ajuste real lo requiere. |
| systemd-nologin.conf | Regla de tmpfiles que prepara /run/nologin durante el arranque. El nombre no identifica una unidad de servicio. |
| /etc/nologin y /run/nologin | Comprobar ambos y NOLOGINS_FILE en login.defs. La compilación sin PAM usa el control de acceso de Shadow. Con PAM, confirmar el módulo y el comportamiento del perfil efectivo. |
| systemd-logind.service | Gestiona sesiones, dispositivos y Getty dinámicos. Para la primera consola fija con Shadow sin PAM, no es requisito inherente a validar una contraseña. La gestión de sesiones y activación dinámica quedan para KRN-012 según el objetivo efectivo. |
| /etc/pam.d y módulos PAM | Su presencia o ausencia aislada no determina qué usa login. Si depende de libpam, revisar configuración de proveedor, fallback e includes, clases, módulos y sus bibliotecas. |

Las fuentes de referencia son [Shadow en LFS 13.1-systemd](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter08/shadow.html),
[la plantilla Getty de systemd 261.2](https://raw.githubusercontent.com/systemd/systemd/v261.2/units/getty@.service.in),
[systemd-user-sessions](https://www.freedesktop.org/software/systemd/man/latest/systemd-user-sessions.service.html)
y [la regla tmpfiles](https://raw.githubusercontent.com/systemd/systemd/v261.2/tmpfiles.d/systemd-nologin.conf).

Para el destino de Kiara todavía se desconoce la presencia y activación
efectiva de systemd-user-sessions, el estado de nologin al arrancar y la
compilación concreta de login. El diagnóstico estático examina configuraciones
persistentes y bibliotecas ELF directas en rutas base. La activación por
generadores y los objetivos, alias y dependencias efectivas se comprueban tras
arrancar. El reporte de KRN-012 de otra copia de ONYX en su rama histórica
documenta un Getty y un login allí; la evidencia no corresponde al destino
de Kiara ni se reprodujo en esta revisión.
