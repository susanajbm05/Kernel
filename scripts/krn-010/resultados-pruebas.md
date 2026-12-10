# Resultados de verificación de KRN-010

## Revisión posterior del supervisor sobre el PR #11

| Control ejecutado | Resultado |
| --- | --- |
| `python3 -B -m unittest discover -s scripts/krn-010 -p test_configurar_lfs.py -q` | 58 de 58 aprobadas en Ubuntu WSL con Python 3.14.4. |
| `bash -n` | 8 de 8 scripts aprobados en Git Bash. |
| `git diff --check` y `git diff --cached --check` | Código 0. |
| `pwck -r -R` y `grpck -r -R` | Código 0 en una raíz temporal con las cuatro bases sintéticas. Los archivos se conservaron. |

Los 50 casos anteriores siguen en la suite. Las ocho pruebas nuevas
cubren `x` en ambas bases protegidas, conservación de formatos de
credenciales y bloqueos, rechazo de reparación insegura, `0400` frente
a `0600`, propietario de grupo incorrecto, identidades estáticas
faltantes con y sin activación, colisiones GID 14, 16 y 18, GID de
`input` y `kvm`, propietarios numéricos, ACL, referencias udev y
systemd, y evidencia de versión suficiente, insuficiente o incompatible.

En el código anterior, `x` ya fallaba como campo protegido, con un
mensaje genérico que no identificaba la entrada. La validación aceptaba
otros formatos ambiguos. `0400` era un modo legible aceptado y el plan
de inicialización dejaba intactas las bases ya presentes. El origen de
esos valores en la copia real sigue pendiente de verificación.

Los resultados de abajo son históricos. Queda pendiente ensayar esta
revisión sobre una copia modificable autorizada de LFS.

## Corrección complementaria del 10 de diciembre de 2026

| Verificación | Resultado |
| --- | --- |
| `python3 -B -m unittest discover -s scripts/krn-010 -p test_configurar_lfs.py -q` | 50 de 50 aprobadas en Ubuntu WSL con Python 3.14.4. |
| `bash -n` | 8 de 8 scripts aprobados en Git Bash 5.3.15. |
| `git diff --check` y `git diff --cached --check` | Código 0. |

Las nueve regresiones nuevas cubren UID incorrecto, GID primario incorrecto,
grupo privado ausente o con GID distinto, resolución de un UID numérico
con plan idempotente, reutilización de cuenta estática con DynamicUser,
incoherencia con la base protegida, bloqueo antes de inicializar bases
como efecto secundario y alta con grupo preexistente correcto.
También se amplió la prueba de la CLI para verificar que diagnóstico,
simulación y aplicación devuelven 2 por GID incorrecto sin pedir
confirmación ni escribir. La suite comprobó en raíces temporales la
conservación de registros ajenos, los permisos, el respaldo, la
reversión y la ausencia de cambios al repetir el plan.

La validación de esta corrección en LFS real queda pendiente.

## Revisión de observaciones del 5 de diciembre de 2026

| Verificación | Entorno y resultado |
| --- | --- |
| python3 -B -m unittest -v | Ubuntu WSL, 41 aprobadas, incluidas las 34 anteriores. Raíces temporales, montajes simulados y fixtures para los metadatos ELF de consola. |
| bash configurar-lfs.sh --help | Ubuntu WSL, código 0, con importación aislada del configurador y sus módulos. |
| bash -n | Git Bash, 8 scripts aprobados. |
| git diff --check | Windows, código 0. |
| Escaneo de credenciales | Sin coincidencias de los patrones de claves privadas, tokens GitHub ni hashes de contraseña modulares. |

Las regresiones cubren la ausencia del marcador, una fuente alternativa válida,
versiones contradictorias, evidencia insuficiente, init ajeno a systemd y un
cambio de versión entre la confirmación y la escritura. También cubren las
unidades de consola presentes o ausentes, dependencias, indicadores de PAM,
metadatos de un login sin enlace directo a PAM y contraseñas bloqueadas sin
exponer su contenido. Se conservan las pruebas anteriores de UID/GID y
autenticación.

El arranque, la detección de dependencias en la instalación de Kiara y el
inicio de sesión real quedan pendientes de KRN-012. Esta revisión se ejecutó
sin montar ni modificar la VM o el VDI.

## Entrega anterior

Fecha de entrega en Tegucigalpa: 2026-12-04.

| Verificación | Entorno y resultado |
| --- | --- |
| python3 -B -m unittest -v | Ubuntu WSL, 34 aprobadas, código 0. Raíces temporales con fixtures y montajes simulados. |
| Python en modo aislado con --help | Ubuntu WSL, código 0. Carga el módulo de auditoría desde el directorio del configurador. |
| bash -n | Git Bash, 8 scripts aprobados. |
| git diff --check | Windows, código 0. |
| Escaneo de credenciales | Sin coincidencias de patrones de claves privadas, tokens GitHub ni hashes de contraseña modulares en el directorio de entrega. |

La suite comprobó duplicados de nombre e ID, referencias primarias,
coherencia de las bases, conflictos ONYX, requisitos de servicios y sockets,
D-Bus, sobreescrituras de unidades y DynamicUser. En raíces temporales
también comprobó propiedad y permisos POSIX, simulación, confirmaciones,
aplicación, respaldo, reversión ante fallo e idempotencia.

Los casos de alta simularon uuidd (UID/GID 80) y detectaron el requisito de
messagebus (UID/GID 18) en un D-Bus de prueba. También se simuló un requisito
de grupo clock (GID 14). Las cuentas y grupos de una instalación real
dependen de sus unidades y de su configuración efectiva.

La [evidencia histórica de ONYX](evidencia-krn010.txt) conserva su propio
alcance y estado de verificación según [validación](validacion.md).
La verificación de esta entrega se limitó al repositorio y a Ubuntu WSL.
La [validación en la copia real de Kiara](integracion-kiara.md) sigue pendiente.
