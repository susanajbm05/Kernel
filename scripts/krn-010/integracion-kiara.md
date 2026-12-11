# Integración KRN-010 en la copia de Kiara

Usa Linux From Scratch **13.1-systemd**. Diagnóstico y simulación se pueden
ejecutar con /etc/lfs-release ausente. Contrasta la identificación alternativa
de /etc/os-release, /usr/lib/os-release o /etc/lsb-release con los registros de
compilación de la copia y con [el capítulo 11.1](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter11/theend.html).
Comprueba que /sbin/init resuelve al binario systemd de esa raíz. Ante evidencia
insuficiente o contradictoria, conserva el montaje en solo lectura y recupera
los metadatos originales de la instalación. Un marcador recién escrito sin
una fuente verificable no constituye evidencia.

## Diagnóstico y simulación

Para repetir la validación con escritura hace falta una copia aislada
autorizada. Sigue el [procedimiento de clonación y ensayo](validacion.md#ensayo-en-una-copia-modificable-autorizada).
La evidencia histórica de solo lectura tiene un alcance independiente.

1. Trabaja desde Ubuntu Live con la copia de Kiara detenida y sin otros escritores.
   Identifica la partición con el inventario de discos y un sondeo directo del
   superblock. Monta la raíz ext4 en un directorio dedicado con ro,noload y sin
   submontajes. Si el volumen requiere recuperación, resuélvela primero sobre
   una copia de trabajo separada.
2. Verifica que el origen, la raíz del sistema de archivos, el UUID y el modo
   corresponden a la copia. Define LFS_ROOT, LFS_DEVICE y LFS_UUID según ese
   inventario. Conserva un respaldo recuperable previo, fuera de la copia y con
   acceso restringido. Las copias de las cuatro bases son material privado.
3. Desde el directorio de KRN-010, ejecuta el diagnóstico y la simulación.
   Un código 2 del diagnóstico indica conflictos, altas pendientes o metadatos
   por revisar. La simulación explica qué cambios puede hacer el configurador.

~~~bash
lsblk -o NAME,TYPE,SIZE,FSTYPE,UUID,MOUNTPOINTS
sudo blkid -p -- "$LFS_DEVICE"
findmnt --mountpoint "$LFS_ROOT" -o TARGET,SOURCE,FSTYPE,FSROOT,UUID,VFS-OPTIONS,FS-OPTIONS
sudo bash configurar-lfs.sh --diagnose --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
sudo bash configurar-lfs.sh --dry-run --service-accounts \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
~~~

El ámbito de cuentas conserva fstab, hostname, hosts, locale.conf y nsswitch.conf.
Los lanzadores de sistema documentados en [README](README.md) permiten completar
configuración estática por separado cuando falte. Usa el hostname y las opciones
de montaje reales de Kiara. Conserva el texto de sus configuraciones válidas.
Si ambos archivos de autenticación faltan y sus bases públicas usan x, detén la
aplicación, busca respaldos y usa el flujo de inicialización explícita del README
solo cuando se confirme la ausencia de credenciales recuperables.

## Revisión de identidades y conflictos

| Grupo ONYX | GID ONYX | Referencia LFS 13.1-systemd |
| --- | ---: | --- |
| usb | 14 | 14 reservado para clock. usb carece de GID en el capítulo 7.6. |
| input | 16 | 16 reservado para adm. input tiene 24. |
| kvm | 17 | kvm tiene 61. El capítulo 7.6 deja 17 sin asignar. |
| render | 18 | 18 reservado para messagebus. render carece de GID en el capítulo 7.6. |

Ante cualquiera de estos conflictos, detén la aplicación. La tabla de
[capítulo 7.6](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter07/createfiles.html)
reserva identificadores incluso cuando la cuenta o el grupo relacionado todavía
falta. Diseña cualquier migración en un procedimiento aparte tras reunir datos de
la copia real y confirmar quién consume cada identificador.

- Obtén el mapa saneado de nombres y números, y revisa propietarios UID/GID de la
  raíz y de cualquier volumen separado que se use en producción. Incluye
  directorios, sockets, nodos de dispositivos y sistemas de archivos que se
  montarían después. Revisa ACL numéricas de acceso y por defecto, y los archivos
  con capacidades o bits setuid/setgid si se propusiera cambiar propietarios.
- Revisa las reglas udev de /etc/udev/rules.d y /usr/lib/udev/rules.d, las reglas
  tmpfiles en /etc/tmpfiles.d y /usr/lib/tmpfiles.d y la configuración de los
  servicios que referencie nombres o IDs. Incluye usb, input, kvm, render y
  los GID 14, 16, 17, 18, 24 y 61. Coteja también GID primarios y grupos
  suplementarios de las cuentas locales.
- Contrasta el recorrido desde el `default.target` efectivo con las
  aristas que reporte el diagnóstico. Revisa los enlaces de los targets
  alcanzados, aliases, instancias y drop-ins. El diagnóstico separa el
  arranque de la activación por socket, timer u otros eventos conocidos.
  Las unidades instaladas ajenas al grafo quedan fuera de las altas.
  Para servicios con DynamicUser se conservan identidades existentes
  y se revisan grupos suplementarios y referencias numéricas.
  Contrasta en el clon los generadores, activadores externos, configuración
  local de D-Bus y condiciones de arranque. Si una dependencia relevante
  es indeterminada, detener la aplicación de cuentas.
- En los registros históricos de ONYX se identificaron dbus.service y
  getty@tty1.service. Getty no implica crear una cuenta de servicio local. La
  identidad messagebus del daemon D-Bus se verifica en el sistema destino.
  La evidencia histórica carece del inventario completo de Kiara.

~~~bash
# Mapa sin campos de autenticación
sudo awk -F: '{print $1, $3, $4}' "$LFS_ROOT/etc/passwd"
sudo awk -F: '{print $1, $3}' "$LFS_ROOT/etc/group"
for gid in 14 16 17 18 24 61; do
  sudo find "$LFS_ROOT" -xdev -gid "$gid" -printf '%U:%G %m %p\n'
done
# Examinar en privado entradas ACL por ID; requiere getfacl en el anfitrión.
sudo getfacl -R -P -n -- "$LFS_ROOT"
sudo systemctl --root="$LFS_ROOT" list-unit-files --type=service
~~~

Pide a Kiara los mapas saneados, metadatos y resultados de comprobación,
los archivos de identificación y el inventario de paquetes, los fragmentos de
unidades y drop-ins relevantes, las referencias udev/tmpfiles y demonios, y el
inventario numérico de propietarios y ACL. Los contenidos de shadow y gshadow
permanecen en el destino. Los registros pueden contener rutas o datos locales:
revísalos antes de adjuntarlos.

## Decisión de consola para KRN-012

Prioriza el login de Shadow sin PAM indicado en el [capítulo 8.30](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter08/shadow.html)
si coincide con la compilación instalada. El [capítulo 8.81 de Util-linux](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter08/util-linux.html)
deshabilita su propio login para esa instalación. Coteja el registro de
configuración e instalación de Shadow y, desde Ubuntu Live, examina el ELF con
readelf del anfitrión. Revisa el intérprete y las dependencias directas y
transitivas dentro de la raíz de Kiara. Un enlace directo a libpam obliga a
revisar esa dependencia, /etc/pam.d y el perfil efectivo de login, incluidos
los archivos de proveedor, includes y módulos. La ausencia de un perfil suelto
o de un enlace directo no decide por sí sola todo el mecanismo de autenticación.

Para una consola local se necesitan systemd como PID 1, un objetivo efectivo
que alcance una instancia Getty de la TTY elegida, el agetty y el login
efectivos, sus bibliotecas, y una cuenta válida con shell ejecutable, hogar
accesible y contraseña configurada. Verifica ExecStart, los drop-ins y los
enlaces que incorporan la instancia al objetivo. Una plantilla disponible
permite resolver getty@tty1.service pero no prueba que se active. No pruebes
la autenticación con opciones de autologin ni cambies las unidades en KRN-010.

Revisa /etc/login.defs y su NOLOGINS_FILE para Shadow sin PAM. Si el login
usa PAM, revisa pam_nologin junto con /etc/nologin, /run/nologin,
systemd-nologin.conf y systemd-user-sessions.service. El /run observado offline
puede diferir del tmpfs durante el arranque. La [tabla de validación](validacion.md#observaciones-del-supervisor-sobre-consola)
resume la función de cada componente.

Si la cuenta elegida tiene la contraseña bloqueada, pide a su responsable
aprovisionarla en una sesión administrativa autorizada sobre el destino,
mediante passwd interactivo para esa cuenta. Usa una cuenta local ordinaria
cuando sea viable. Introduce la contraseña únicamente en el prompt de passwd.
Registra estado con passwd -S o con el diagnóstico, sin guardar el secreto ni
leer los campos protegidos en pantalla. Conserva el estado actual de root.
Una cuenta necesaria para un servicio puede seguir bloqueada.

## Aplicación y validación

1. Tras la revisión, desmonta y monta la misma partición en rw con recuperación
   ext4 normal. Repite findmnt y blkid para comprobar raíz y UUID.
2. Ejecuta el comando explícito en una terminal interactiva. Confirma el UUID y
   la revisión del inventario cuando el plan incluya altas. Guarda la ruta del
   respaldo que imprime el configurador.
3. Desmonta y vuelve a montar en ro,noload. Repite el diagnóstico y la simulación.
   Deben quedar sin conflictos y sin cambios por aplicar. Comprueba las bases con
   las herramientas Shadow del anfitrión. Registra códigos de salida y redacta
   cualquier salida que pueda contener contenido privado antes de compartirla.

~~~bash
sudo bash configurar-lfs.sh --apply --service-accounts \
  --root "$LFS_ROOT" --device "$LFS_DEVICE" --uuid "$LFS_UUID"
sudo pwck -r -R "$LFS_ROOT"
sudo grpck -r -R "$LFS_ROOT"
sudo stat -c '%n %u:%g %a' "$LFS_ROOT"/etc/{passwd,group,shadow,gshadow}
sudo findmnt --verify --tab-file "$LFS_ROOT/etc/fstab"
~~~

Los modos esperados para las bases públicas son 0644 y para las protegidas 0600,
con UID/GID 0:0. Revisa también hostname, hosts, locale y la política NSS.
Contrasta las dependencias y cuenta efectiva de cada unidad requerida con
systemctl cat, systemctl show y systemctl list-dependencies desde el LFS
arrancado cuando su responsable habilite esa ventana. Deja el arranque y la
activación de servicios en el flujo KRN-012. Registra PID 1, objetivo alcanzado,
estado y resultado de getty@tty1.service, unidades fallidas, estado efectivo de
/run/nologin y, si la cuenta está aprovisionada, entrada manual en tty1.
Ya dentro de la sesión, registra id, tty, HOME, pwd y la salida de sesión.
Consulta journalctl -b -u getty@tty1.service para investigar fallos sin publicar
datos privados. La evidencia offline por sí sola deja el acceso pendiente.

Si necesitas revertir, sigue [Reversión](README.md#reversión). Identifica el
respaldo de esa ejecución y comprueba cada estado contra su manifiesto antes de
restaurar o retirar una ruta. Si la aplicación quedó interrumpida, valida las
cuatro bases como conjunto antes de iniciar sesión. Usa el respaldo externo si
el sistema de archivos o el respaldo local no se pueden recuperar.
