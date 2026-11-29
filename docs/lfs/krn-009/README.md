# KRN-009 — Construcción de paquetes finales del sistema LFS

## Objetivo

Construir, instalar y verificar paquetes finales y dependencias del entorno
Linux From Scratch (LFS) 13.1-systemd utilizado para el proyecto ONYX OS.

El trabajo incluyó la revisión de la imagen base, la compilación e instalación
de paquetes, la ejecución de pruebas y la conservación de registros técnicos.

## Documentación de la actividad

- [Informe final de KRN-009](KRN-009-informe-final.md): actividades realizadas,
  paquetes trabajados, resultados de pruebas, limitaciones y conclusión.
- [Registros de ejecución](registros/): salidas de configuración, compilación,
  instalación y pruebas de los paquetes.

## Diagnóstico inicial

Los siguientes archivos corresponden a la inspección inicial de la imagen LFS,
realizada el 25 y 26 de noviembre de 2026. Representan el estado de la base
antes de continuar con los trabajos de construcción e instalación.

- `evidencia-20261125-234601.txt`
- `evidencia-20261126-093559.txt`
- `evidencia-20261126-101043.txt`

El diagnóstico automatizado inicial se conserva en:

- `scripts/krn-009/diagnostico-lfs.sh`

Este script realiza una inspección de la base y no representa el procedimiento
de construcción de todos los paquetes documentados en el informe final.

## Entorno de trabajo

- Sistema anfitrión: Ubuntu en máquina virtual.
- Arquitectura de la instalación LFS: x86-64.
- Partición de trabajo: `/dev/sdb1`.
- Sistema de archivos: ext4.
- Punto de montaje de trabajo: `/mnt/lfs-krn009`.
- UUID: `35aff4c3-b09a-4f70-ba0c-ee1608655e6d`.

## Alcance y consideraciones

El informe final distingue entre paquetes compilados e instalados durante
KRN-009 y componentes que ya estaban presentes en la imagen base.

Los resultados de las pruebas se presentan individualmente. Algunas suites
tuvieron fallos o ejecuciones parciales debido a las condiciones del entorno;
por ello, no se afirma que todas las pruebas de LFS hayan finalizado
satisfactoriamente.

Los aspectos de configuración de arranque, particionado e integración del
kernel se documentan en las actividades correspondientes del proyecto y no
forman parte del alcance de este informe.
