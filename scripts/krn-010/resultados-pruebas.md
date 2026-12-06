# Resultados de verificación de KRN-010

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
