# KRN-010 — Configuración de la raíz LFS

Para integrar esta entrega en la copia de Kiara, sigue la
[guía de integración de LFS 13.1-systemd](integracion-kiara.md). Incluye el
diagnóstico de las cuatro bases, la revisión de UID/GID y el alcance de
cuentas de servicio. La [referencia de cuentas y grupos](referencia-lfs.json)
contiene únicamente nombres, identificadores y metadatos de referencia.

Los registros históricos de ONYX que siguen corresponden a otra copia y
deben interpretarse según su procedencia en [validación](validacion.md).

## Identidades de servicio en LFS 13.1-systemd

Para cada cuenta estática requerida, la auditoría comprueba que el UID y
el GID primario de `/etc/passwd` concuerden con el usuario y el grupo
privado de `referencia-lfs.json`. El grupo debe existir con ese GID en
`/etc/group`. Se comprueban las colisiones y la coherencia con
`shadow` y `gshadow`. Un grupo privado ausente para una cuenta existente,
una discrepancia de identificador o una cuenta requerida sin referencia
bloquean el plan y requieren revisión manual.

El diagnóstico y la aplicación comparten la auditoría, que se repite
tras confirmar. Las cuentas dinámicas quedan a cargo de systemd. Si
`DynamicUser=` reutiliza una cuenta estática detectada, se valida como
tal. Las altas requieren las bases protegidas ya inicializadas y crean
únicamente las identidades estáticas necesarias, con contraseña
bloqueada y `/usr/bin/false`. Se preservan las identidades, pertenencias,
directorios y registros de autenticación preexistentes.

La suite registró **90 de 90 pruebas aprobadas** en Ubuntu WSL con raíces
temporales. La validación en LFS real de esta corrección sigue pendiente.
Consulta [los resultados](resultados-pruebas.md).

## Diagnóstico de autenticación y conflictos GID

`x` remite a la base protegida cuando aparece en `passwd` o `group`.
Si aparece dentro de `shadow` o `gshadow`, la auditoría indica el archivo
y la cuenta o grupo afectados. También distingue credenciales reconocibles,
marcadores bloqueados y campos que requieren revisión. Las credenciales
existentes se conservan. La lectura admite algunos modos restrictivos
para poder diagnosticar la copia, pero la aplicación exige `root:root`
y `0644` para las bases públicas y `0600` para las protegidas.

Las altas parten del `default.target` efectivo. El diagnóstico muestra
qué unidad y qué relación justifican cada servicio de arranque o
activado por evento. Los enlaces persistentes se consideran solo
para targets alcanzados. Las unidades ajenas quedan fuera de las altas.
Una referencia relevante que no puede resolverse, una máscara
obligatoria o una instancia requerida que no puede identificarse
reporta un grafo indeterminado y bloquea el alcance de cuentas.
Para las cuentas estáticas alcanzables se revisan shell y directorio.
Los directorios de ejecución se comprueban tras el arranque.

Una unidad ausente en `Wants=` genera una advertencia. Los enlaces
rotos, las configuraciones ilegibles y las referencias obligatorias
sin resolver siguen bloqueando. `-.slice`, `system.slice`, `init.scope`
y `-.mount` se reconocen como unidades implícitas sin generar archivos.
Las máscaras y los drop-ins explícitos siguen siendo efectivos.

Ante colisiones GID, el diagnóstico lista el identificador afectado, el
grupo y las referencias encontradas a propietarios numéricos, ACL,
udev y systemd. La revisión se completa en una copia aislada mediante
el [procedimiento de ensayo](validacion.md#ensayo-en-una-copia-modificable-autorizada).

## Migración controlada de GID

`migrar_gid.py` migra los cuatro grupos revisados. Requiere un dry-run
sobre el clon en solo lectura y un plan privado guardado en el anfitrión.
Vuelve a verificar las bases, el montaje y las dependencias antes de
aplicar. Respalda las cuatro bases con sus metadatos y cambia solo
los GID acordados en `group`. Las altas posteriores se realizan con
`configurar-lfs.sh --service-accounts`. Consulta los
[comandos de ensayo y aplicación](validacion.md#migraci%C3%B3n-controlada-en-el-clon).

## Versión del destino y consola

El bloqueo anterior ocurría antes de inspeccionar el destino porque exigía
/etc/lfs-release. El [capítulo 11.1](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter11/theend.html)
lo recomienda como marcador opcional. Diagnóstico y simulación pueden continuar
si falta. El configurador consulta también /etc/os-release, /usr/lib/os-release y
/etc/lsb-release. Una contradicción se reporta y hace que la comprobación falle.

Para aplicar se necesita una declaración exacta de LFS 13.1-systemd en al menos
una fuente protegida, sin declaraciones incompatibles, y un init que resuelva
al ELF de systemd instalado. El configurador repite la comprobación tras la
confirmación y con la raíz fijada. La presencia de systemd por sí sola deja la
versión indeterminada. Si falta identificación suficiente, recupera las fuentes
originales de la instalación antes de aplicar.

El diagnóstico de consola informa sobre unidades, enlaces, nologin, PAM,
ejecutables, dependencias ELF directas y el estado de contraseña de cada cuenta.
Shadow sin PAM es la primera ruta que debe evaluarse para la consola de Kiara.
El [procedimiento](integracion-kiara.md) separa esa comprobación offline de
la evidencia que deberá obtenerse tras un arranque para KRN-012.

## Evidencia del cierre técnico

Consolidación del 2 de diciembre de 2026 a partir de los resultados reportados
por el equipo desde Ubuntu Live. Las sumas SHA-256 y las salidas originales
de esa sesión no se adjuntaron al repositorio.

| Comprobación | Resultado reportado |
| --- | --- |
| Identidad del volumen | `/dev/sda1`, ext4, UUID `35aff4c3-b09a-4f70-ba0c-ee1608655e6d`, raíz `/mnt/onyx`. El volumen quedó en solo lectura. |
| Configuración del sistema | `--system-config` aplicado. Hostname definitivo `onyx`. Se verificó por SHA-256 la integridad de `fstab`, `hostname`, `hosts` y `nsswitch.conf`. |
| Repetición de la configuración | `--dry-run --system-config` devolvió `[PLAN] Sin cambios de archivos.` |
| Autenticación | Inicialización autorizada por el equipo Kernel. `shadow` y `gshadow` quedaron como `root:root`, modo `0600`, con contraseñas bloqueadas. |
| Conservación de cuentas | `passwd` y `group` coincidieron byte por byte con sus respaldos según la comparación SHA-256. |
| Repetición de autenticación | `--dry-run --initialize-auth --preserve-public-auth` devolvió `[PLAN] Sin cambios de archivos.` |
| Coherencia de las bases | `pwck -r` y `grpck -r` devolvieron código `0`. |
| Pruebas en Ubuntu Live | 27 de 27 aprobadas. |
| Recuperación | Instantáneas disponibles según el equipo: `Base-KRN009`, `Pre-Aplicacion-KRN010` y `Post-SystemConfig-KRN010`. |

### Nueva validación offline del estado activo

La [captura de Onyx-KRN010](evidencia-krn010.txt) registra el volumen ext4
`/dev/sda1` montado en `/mnt/onyx` con `ro,relatime,norecovery`. Confirma la
presencia de `fstab`, `hostname`, `hosts`, `nsswitch.conf`, `shadow`,
`gshadow` y `locale.conf`, todos de `root:root`. Las bases protegidas tienen
modo `0600` y ambos verificadores, `pwck -r` y `grpck -r`, devolvieron `0`.

El estado activo contiene los archivos que el revisor encontró ausentes.
Sigue pendiente identificar la instantánea o copia que examinó. La captura
confirma la presencia de systemd, el destino de `/sbin/init` y la declaración
`LANG=es_HN.UTF-8`. Dentro del chroot de LFS, `locale -a` listó
`es_HN.utf8` y `locale`, ejecutado con `env -i` y `LANG=es_HN.UTF-8`,
mostró las doce categorías con ese valor y sin advertencias. El volumen
permaneció en solo lectura con `norecovery`. Falta comprobar que una sesión
normal de Onyx herede y use el locale después del arranque.
La [auditoría](validacion.md#evidencia-offline-del-estado-activo)
recoge la identidad de los medios, los SHA-256 exactos y el alcance de cada
comprobación.

Las pruebas automatizadas de esa revisión histórica se ejecutaron en Ubuntu WSL,
con raíces temporales. Pasaron las 27, incluidas las pruebas POSIX. La
[auditoría y el protocolo de recaptura](validacion.md) distinguen esta
ejecución, las comprobaciones offline reportadas y las pendientes al arrancar.

### Alcance del cierre

La revisión de la rama y del historial local no encontró criterios formales
de aceptación de KRN-010. La documentación de KRN-009 identifica la base
LFS, y la de KRN-008 describe la preparación del chroot. Los resultados
anteriores respaldan el envío a revisión técnica del trabajo offline. El
cierre formal queda sujeto a los criterios de la incidencia que confirme
el equipo Kernel.

Pendientes de validación en Onyx: arranque real, asignación interactiva de
contraseñas e inicio de sesión. La presencia de binarios y unidades de
systemd permite una comprobación estática. Aún falta verificar systemd como
PID 1, los montajes efectivos, la resolución NSS y el locale en ejecución.
`locale.conf` queda fuera del alcance de los dos modos aplicados.

Una interrupción entre los reemplazos de archivos puede dejar un estado
parcial. El procedimiento de reversión usa el manifiesto y las copias.
Restaurar `Pre-Aplicacion-KRN010` también revierte la configuración del
sistema. Para conservar esa fase al revertir la inicialización, verifica
que `Post-SystemConfig-KRN010` corresponda al estado posterior a la
configuración general y anterior a la inicialización de autenticación.

## Lanzadores con parámetros explícitos

En Ubuntu Live, define las variables con los valores del volumen identificado
mediante `lsblk`, `blkid -p` y `findmnt`. El ejemplo lee los valores desde la
terminal y los pasa como argumentos. Usa el hostname aplicado si buscas
comprobar idempotencia. Conserva juntos los archivos de `scripts/krn-010/`
en un directorio de confianza, incluido `lanzador-lfs.sh`.

```bash
read -r -p 'Punto de montaje exacto: ' LFS_ROOT
read -r -p 'Dispositivo de bloques: ' LFS_DEVICE
read -r -p 'UUID ext4 verificado: ' LFS_UUID
read -r -p 'Hostname previsto: ' LFS_HOSTNAME

sudo bash scripts/krn-010/ejecutar-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
sudo bash scripts/krn-010/ejecutar-system-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" --hostname "$LFS_HOSTNAME"
sudo bash scripts/krn-010/ejecutar-auth-dry-run.sh \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
```

Las simulaciones requieren un montaje de solo lectura y rechazan `--apply`.
La simulación de autenticación exige conservar `passwd` y `group`, al igual
que su aplicación. Los lanzadores de aplicación requieren `--apply`, una
terminal interactiva y las confirmaciones descritas abajo. Consulta el
[protocolo de validación](validacion.md) para inspeccionar una copia con
protección de bloque y sin reproducir el journal.

## Diagnóstico de la raíz

Desde Ubuntu Live, con la raíz de LFS 13.1-systemd ya montada en **solo lectura**
en `$LFS_ROOT`, ejecuta desde la raíz del repositorio:

```bash
findmnt -lnR -o TARGET,SOURCE,FSTYPE,UUID,VFS-OPTIONS,FS-OPTIONS --mountpoint "$LFS_ROOT"
sudo bash scripts/krn-010/diagnostico-lfs.sh "$LFS_ROOT"
```

Confirma que el origen corresponde al disco entregado para KRN-009. Su entorno
registró ext4 y UUID `35aff4c3-b09a-4f70-ba0c-ee1608655e6d`. Una copia puede
tener otro UUID. El informe lista también los dispositivos visibles desde Ubuntu
Live para contrastarlos con la raíz y con las entradas adicionales de `fstab`.

El diagnóstico requiere Bash, GNU coreutils, awk y util-linux en Ubuntu Live.
`sudo` permite inspeccionar metadatos y archivos de configuración con permisos
restringidos. El contenido de `/etc/shadow` nunca se abre. El diagnóstico
rechaza montajes en escritura para evitar incluso actualizaciones de atime y
envía el informe a la salida estándar. Si el disco ext4 se montó antes de la
inspección, la opción `noload` en ese montaje impide la reproducción del journal.

**[OK]** confirma una comprobación estática, **[FALTA]** indica un requisito
ausente o una ruta sin resolver y **[REVISAR]** identifica una comprobación
inconclusa o pendiente de validar en el sistema arrancado. El código de salida
`0` indica que se completó el informe, incluso con hallazgos. El código `1`
indica un error de uso o de preparación. El arranque, el inicio de sesión y la
resolución efectiva se comprueban posteriormente dentro de LFS arrancado.

## Revisión de KRN-008

El script está en [`scripts/krn-008/preparar-chroot.sh`](../krn-008/preparar-chroot.sh).
Recibe la raíz mediante `LFS` (por defecto `/mnt/lfs`) y el modo mediante el
primer argumento (por defecto `--check`). Requiere Bash, UID 0, una ruta
absoluta distinta de la raíz anfitriona, un punto de montaje y
`mount`, `mountpoint`, `findmnt`, `chroot`, `mkdir`, `umount`, `realpath`,
`cksum` y `awk`. Comprueba `usr/bin/env` y `bin/bash` como ejecutables
y la existencia de `usr/bin`, `usr/sbin` y `usr/lib`.

- `--check` sale tras las comprobaciones y antes de preparar los montajes o
  recuperar su estado. KRN-010 reutiliza el patrón de validar la ruta y el
  montaje con `realpath` y `findmnt`, y resuelve los enlaces de LFS desde su
  propia raíz.
- `--mount` y `--chroot` exigen escritura. Pueden crear directorios para
  montajes virtuales, montar `/dev`, `/dev/pts`, `/proc`, `/sys` y `/run`,
  y escribir o eliminar registros en `/run/krn-008-montajes-*.txt` del
  anfitrión y sus temporales. `--mount` deja montajes activos al tener éxito.
  `--chroot` abre un shell de inicio y al salir intenta desmontar los
  montajes que tiene registrados.

El [diagnóstico de KRN-009](../krn-009/diagnostico-lfs.sh) monta el disco si
es necesario y escribe su informe en el repositorio. KRN-010 toma de él las
consultas de inventario y opera sobre el montaje ya disponible.

## Plan de configuración offline

La herramienta de configuración requiere Ubuntu Live con Bash, Python 3.8 o
posterior, util-linux y Glibc. Ejecuta desde el repositorio con la raíz ext4
montada en solo lectura. Para el UUID registrado en KRN-009:

```bash
sudo bash scripts/krn-010/configurar-lfs.sh --dry-run \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
```

Para previsualizar también la cuenta y el hostname, añade
`--user NOMBRE` y `--hostname NOMBRE` con los valores acordados. Usa el
dispositivo y UUID reales si inspeccionas una copia con otra identidad.
`--dry-run` no crea archivos, respaldos ni bloqueos. El código de salida `0`
indica que no se encontraron bloqueos en lo inspeccionado, `2` indica
hallazgos que impiden aplicar y `1` indica un error de preparación o ejecución.

`--apply` en el modo general exige ambos nombres, montaje previo en lectura y escritura y que
el operador escriba el UUID completo en una terminal interactiva cuando haya
cambios. Comprueba el punto de montaje, dispositivo, UUID del superblock e
inventario visible. Rechaza un volumen montado también en otra ruta, los
submontajes y los UUID duplicados. Para aplicar, mantén el disco offline y
sin otras sesiones que puedan modificarlo. El bloqueo coordina otras
ejecuciones de este script. Usa primero una copia de prueba del disco.

La aplicación conserva la selección de arranque de systemd y comprueba
`init` y las unidades principales. Prepara la entrada ext4 de la raíz en
`fstab`, conserva sus entradas adicionales si la entrada de raíz coincide
con el plan y no agrega swap. Mantiene `localhost`, agrega la asociación del
hostname a `127.0.1.1` y comprueba la política NSS de LFS systemd y la presencia
de sus módulos. Conserva el `LANG=es_HN.UTF-8` existente. La única invocación a
`localedef` es `--list-archive` sobre la ruta absoluta del archivo
perteneciente a LFS. El índice del archivo confirma la presencia del locale.
La carga efectiva por Glibc, la resolución NSS y systemd como PID 1 requieren
validación en Onyx arrancado. El script no monta dispositivos ni modifica
GRUB, el kernel o las particiones.

### Bloqueos que requieren intervención

- Si falta `shadow` o `gshadow`, la migración offline solo admite marcas
  de bloqueo reconocidas. En `group` admite también un campo vacío que pasa
  a quedar bloqueado. Una referencia `x` sin entrada protegida, una
  contraseña vacía en `passwd`, un campo inesperado o una relación incoherente
  entre las cuatro bases detienen la aplicación. Recupera un conjunto
  coherente de archivos de la misma instalación. Si no existe respaldo y hay
  que restablecer una credencial, hazlo en una copia aislada de Onyx,
  arrancada o mediante un chroot verificado explícitamente para esa raíz y
  siguiendo el procedimiento de Shadow de LFS. Evita ejecutar las herramientas de
  cuentas directamente desde la sesión de Ubuntu Live.
- Una cuenta nueva recibe grupo propio, un directorio personal vacío y
  autenticación por contraseña bloqueada. El script no ejecuta herramientas
  de cuentas, configura credenciales ni concede privilegios administrativos.
  La activación posterior de la cuenta se hace dentro de Onyx.
- Si falta el locale en el archivo de Glibc de LFS, o se almacenó solo
  en directorios individuales, se bloquea la aplicación. Verifica o genera
  el locale dentro de una copia aislada de LFS con su propio Glibc y sus
  datos de internacionalización antes de reintentar. Un resultado de
  `locale -a` en Ubuntu Live no verifica el locale de Onyx.
- Los enlaces en rutas administradas, los permisos inseguros, los atributos
  extendidos y las configuraciones incompatibles se bloquean para revisión.

### Configurar solo fstab, hostname, hosts y NSS

Usa `--system-config` con un hostname simple en minúsculas, por ejemplo
`onyx`. Este modo opera exclusivamente sobre esos cuatro archivos.
Las bases de autenticación y `locale.conf` quedan fuera de la inspección,
del plan y del respaldo. El modo rechaza `--user` y es incompatible con
`--initialize-auth`.

Desde Ubuntu Live, con la raíz de KRN-009 ya montada en solo lectura:

```bash
sudo bash scripts/krn-010/configurar-lfs.sh --dry-run --system-config \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" --hostname "$LFS_HOSTNAME"
```

#### Aplicación autorizada en Ubuntu Live

Usa el [lanzador de aplicación](ejecutar-system-apply.sh) desde una copia
completa y de confianza del directorio. Pasa los mismos valores verificados
durante la simulación. La opción explícita `--apply` habilita la solicitud
interactiva de confirmación.

1. Confirma el hostname y la autorización para cambiar el montaje. Identifica
   la instantánea previa a la aplicación, conserva la base de KRN-009 y
   contrasta el dispositivo, el UUID único y el montaje exacto con el
   resultado de la simulación. Mantén la raíz offline, sin submontajes ni
   otros procesos que la modifiquen.
2. Solo después de autorizar las escrituras, desmonta la raíz de solo lectura
   y móntala de nuevo en modo normal de escritura. El montaje en escritura
   puede reproducir el journal de ext4 y escribir en el volumen antes de que
   arranque el lanzador.

   ```bash
   sudo umount -- "$LFS_ROOT"
   sudo mount -t ext4 -o rw -- "$LFS_DEVICE" "$LFS_ROOT"
   ```

3. Ejecuta desde la raíz del repositorio:

   ```bash
   sudo bash scripts/krn-010/ejecutar-system-apply.sh --apply \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID" --hostname "$LFS_HOSTNAME"
   ```

   El lanzador comprueba el montaje, el tipo y el UUID del superblock y
   pide escribir el hostname elegido. El configurador presenta el plan y, si hay
   cambios, solicita el UUID completo antes de crear el respaldo. El
   lanzador no cambia montajes. Conserva la ruta del manifiesto que
   imprime el configurador.

El `fstab` nuevo contiene únicamente la raíz ext4 por UUID. Se preservan
las entradas adicionales de un `fstab` existente si su entrada de raíz
coincide. El modo comprueba la política NSS y la presencia estática de sus
módulos. Una configuración incompatible detiene la aplicación.

#### Comprobación posterior

Desmonta el volumen cuando termine la aplicación y vuelve a montarlo en
solo lectura con `ro,noload`. Ejecuta de nuevo el ejemplo de
`--dry-run --system-config` con los mismos valores. Debe indicar
`[PLAN] Sin cambios de archivos.`. Revisa que `fstab` tenga una única
entrada de raíz con el UUID esperado, que `hostname` contenga `onyx`,
que `hosts` conserve `localhost` y asocie `onyx` con `127.0.1.1`, y que
`nsswitch.conf` contenga la política prevista. Comprueba el manifiesto y
verifica que solo incluya rutas de los cuatro archivos administrados.
La resolución real y el montaje en el primer arranque se comprueban en
Onyx arrancado.

El bloqueo solo coordina ejecuciones del configurador. Las comprobaciones
de rutas y el reemplazo atómico por archivo dependen de mantener el
volumen offline y sin editores concurrentes. Si hay una interrupción
entre archivos o se pierde la identidad del montaje, sigue la sección de
reversión antes de volver a ejecutar. El respaldo local reside en el
mismo volumen. La instantánea previa es el punto de recuperación si ese
volumen deja de estar disponible.

### Inicialización explícita para una base LFS sin shadow ni gshadow

Usa esta fase si el diagnóstico muestra ambas bases ausentes y los campos
públicos contienen los marcadores iniciales de LFS. Comprueba antes si hay
respaldos externos, instantáneas o copias de la misma instalación. El modo
de inicialización detecta los nombres de respaldo `-`, `.bak`, `.old` y
`.orig` en LFS, pero esa comprobación no abarca copias externas. Si aparece
una base protegida parcial, un respaldo local, un campo vacío o inesperado,
o una incoherencia de cuentas y grupos, el modo se detiene. Recupera
credenciales existentes cuando sea posible.

Con `$LFS_ROOT` en solo lectura, para previsualizar exclusivamente las bases:

```bash
sudo bash scripts/krn-010/configurar-lfs.sh --dry-run --initialize-auth --preserve-public-auth \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
```

Usa el dispositivo y UUID reales si cambian en una copia de prueba. Con
todos los campos públicos ya en `x`, el plan debe anunciar solamente
`/etc/shadow` y `/etc/gshadow`. Los campos protegidos nuevos se inicializan
con `!`, que bloquea la contraseña. Las marcas de bloqueo reconocidas
que ya existan se conservan y pasan a la base protegida si estaban en la
pública. Se conservan UID, GID, nombres, shells, hogares y pertenencias.
Una segunda inspección con ambas bases presentes y coherentes muestra un
plan sin cambios.

**Aplicación offline.** Para el volumen confirmado de KRN-009, usa
[`ejecutar-auth-apply.sh`](ejecutar-auth-apply.sh) desde una copia completa
y de confianza del directorio. El lanzador activa `--preserve-public-auth`.
Si el plan requiere escribir `passwd` o `group`, se detiene. El modo
rechaza `--hostname` y `--user` y mantiene fuera de su alcance los archivos
del modo `--system-config` y `locale.conf`.

1. Confirma el dispositivo y conserva un punto de recuperación del estado
   actual, posterior a la aplicación de `--system-config`. Restaurar una
   instantánea anterior a esa aplicación también revertiría esa configuración.
2. Si está autorizado escribir, desmonta la raíz de solo lectura y monta
   el dispositivo verificado en modo ext4 normal de lectura y escritura.
   Usa el procedimiento de montaje de la sección anterior. El montaje
   puede reproducir el journal. Mantén el volumen offline y sin
   submontajes ni editores concurrentes.
3. Desde la raíz del repositorio, ejecuta:

   ```bash
   sudo bash scripts/krn-010/ejecutar-auth-apply.sh --apply \
     --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
   ```

   Revisa que el plan solo proponga crear `/etc/shadow` y `/etc/gshadow`.
   Escribe el UUID completo y luego `INICIALIZAR SIN RECUPERAR CREDENCIALES`
   para autorizar la creación con contraseñas bloqueadas y confirmar que
   no hay credenciales recuperables que deban conservarse. Guarda la ruta
   del manifiesto del respaldo.

Tras bloquear el descriptor de la raíz, se vuelve a comparar el plan. La
operación escribe en la raíz validada mediante ese descriptor y repite las
comprobaciones de dispositivo, UUID y montaje. Las bases nuevas se crean
como `root:root` en modo `0600`. Cada cuenta queda con contraseña
bloqueada, sin hashes predeterminados. El lanzador no monta ni remonta el
dispositivo y el configurador no invoca herramientas de cuentas.

**Comprobación posterior.** Vuelve a montar la raíz en solo lectura con
`ro,noload` y repite la simulación estricta de esta sección. Debe indicar
`[PLAN] Sin cambios de archivos.`. Confirma mediante `stat` que ambas bases
sean `root:root` y `0600`, sin mostrar su contenido. Comprueba que
`passwd` y `group` coincidan byte por byte con sus copias del respaldo
y que el manifiesto solo marque `shadow` y `gshadow` como modificados.
Repite `--dry-run --system-config` con el hostname aplicado para verificar
que la configuración general siga sin cambios.

**Dentro de LFS.** La comprobación estática y la inicialización pueden
hacerse offline. Para validar adicionalmente con las herramientas de la
instalación antes del arranque, usa un chroot verificado de la copia LFS y
ejecuta allí `pwck -r` y `grpck -r`. Establece contraseñas solo de forma
interactiva con el `passwd` de esa instalación, dentro del chroot verificado
o en la consola de Onyx arrancado. La cuenta normal se define por separado.
Deja bloqueadas las cuentas de servicio.

**Primer arranque.** Verifica el inicio de sesión real cuando se hayan
definido las credenciales y esté disponible el arranque de Onyx.

### Reversión

Antes de cambiar la configuración, el script guarda un respaldo en
`/.krn-010-respaldo-*` dentro del volumen LFS, con modo `0700`, copias
`0600` y un `manifiesto.json`. El manifiesto identifica el UUID, los archivos
preexistentes, sus propietarios y modos, las rutas previstas para creación y
las sumas SHA-256 del contenido aplicado. Consérvalo como material sensible.
Cada archivo se sustituye de forma atómica. El conjunto completo puede quedar
parcialmente aplicado tras un corte de energía.

En la inicialización de autenticación, el manifiesto abarca las cuatro
bases, incluidas `passwd` y `group` aunque se conserven intactas. Omite al
revertir las entradas marcadas con `"modificado": false`. Con las dos bases
protegidas inicialmente ausentes y los marcadores públicos intactos, la
reversión solo retira las bases nuevas tras comprobar que sus sumas
coinciden. Una prueba temporal inyecta un fallo al escribir la segunda base
y verifica que la primera se retira y que los archivos anteriores quedan
intactos. La recuperación manual tras una interrupción del sistema sigue
el procedimiento siguiente.

Ante un fallo manejado, el script intenta restaurar los archivos modificados
en orden inverso y retirar el directorio personal si lo creó y sigue vacío.
La prueba de fallo inyectado cubre esta secuencia con una raíz temporal.
Si falla la reversión o se pierde la ejecución:

1. Identifica y verifica el mismo UUID y el montaje exacto desde Ubuntu Live.
   Confirma que el volumen está offline. Identifica el respaldo de la
   ejecución interrumpida por la ruta que imprimió el script.
2. Usa el manifiesto en orden inverso. Para una ruta con copia, compara su
   estado actual con el respaldo y con la suma y los metadatos aplicados.
   Si coincide con el estado aplicado, restaura la copia mediante un temporal en el mismo
   directorio, aplicando el UID, GID y modo del manifiesto antes de renombrar.
   Si ya está en el estado anterior, consérvala. Ante una versión distinta,
   detente y revisa los cambios posteriores.
3. Para una ruta que el manifiesto marca inicialmente ausente, retírala solo
   si sigue siendo un archivo regular y coincide con la suma aplicada.
   Retira el directorio personal únicamente si consta como nuevo, sigue
   vacío y su propietario coincide. Conserva cualquier archivo agregado
   después. Revisa las cuatro bases de cuentas como conjunto antes de usar
   la imagen.

### Pruebas sin el VDI

```bash
for script in scripts/krn-010/*.sh; do bash -n "$script" || exit; done
sudo python3 -B scripts/krn-010/test_configurar_lfs.py -v
```

Las pruebas usan raíces temporales y simulan el inventario de dispositivos.
En Windows pueden comprobar la planificación, el contenido y la reversión
tras un fallo inyectado. Quedan fuera de esa verificación los montajes
ext4 reales, `flock`, la propiedad POSIX, la sincronización de directorios,
el archivo real de locales y la integración con las herramientas de Ubuntu
Live. La prueba de enlaces simbólicos se omite si Windows no permite crearlos.
