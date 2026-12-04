# Resultados de verificación de KRN-010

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
