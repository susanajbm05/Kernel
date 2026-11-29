# KRN-009: Construcción de paquetes finales del sistema LFS

## 1. Objetivo

Construir, instalar y verificar paquetes del sistema base LFS 13.1-systemd en el entorno de trabajo de ONYX OS, registrando los procedimientos y resultados obtenidos.

El trabajo se realizó sobre la instalación LFS ubicada en `/mnt/lfs-krn009`, utilizando el entorno de compilación disponible en la máquina virtual.

## 2. Alcance del trabajo

Las actividades realizadas incluyeron:

- Revisión de las fuentes disponibles en el sistema LFS.
- Configuración y compilación de paquetes.
- Aplicación de ajustes necesarios para compatibilidad con las herramientas del entorno.
- Instalación de paquetes y bibliotecas.
- Ejecución de pruebas cuando fue posible.
- Verificación de comandos, versiones y bibliotecas instaladas.
- Conservación de registros de configuración, compilación, instalación y pruebas.

Este informe documenta el trabajo realizado durante KRN-009. No afirma que se haya reconstruido desde cero la totalidad de los paquetes de LFS ni que todos los componentes presentes en la imagen base hayan sido compilados durante esta tarea.

## 3. Paquetes trabajados

Entre los paquetes cuya compilación e instalación se documentó durante el trabajo se encuentran:

| Paquete | Versión | Resultado documentado |
|---|---:|---|
| GMP | 6.3.0 | Compilado, instalado y probado |
| MPFR | 4.2.2 | Compilado, instalado y probado |
| MPC | 1.4.1 | Compilado, instalado y probado |
| BC | 7.0.3 | Compilado e instalado |
| Tcl | 8.6.18 | Compilado e instalado |
| Expect | 5.45.4 | Compilado e instalado |
| DejaGNU | 1.6.3 | Instalado y probado |
| Automake | 1.18.1 | Compilado e instalado; pruebas parciales |
| Findutils | 4.11.0 | Compilado e instalado |
| Sed | 4.10 | Instalado y probado |
| D-Bus | 1.16.2 | Compilado, instalado y probado |
| libpipeline | 1.5.8 | Compilado e instalado |
| Man-DB | 2.13.1 | Compilado, instalado y probado |
| Procps-ng | 4.0.7 | Compilado, instalado y probado |
| Vim | 9.2.1025 | Compilado e instalado |
| Psmisc | 23.7 | Compilado e instalado |
| Texinfo | 7.3 | Compilado e instalado |
| KBD | 2.10.0 | Compilado e instalado |
| File | 5.48 | Instalado y probado |
| LZ4 | 1.10.0 | Compilado e instalado |
| p11-kit | 0.26.5 | Compilado e instalado |
| libtasn1 | — | Compilado e instalado |
| libtool | 2.6.2 | Instalado y probado |
| MarkupSafe | 3.0.3 | Construido e instalado |
| Jinja2 | 3.1.6 | Construido e instalado |

También se verificaron componentes y dependencias como ACL, Attr, Libcap, Libffi, Elfutils, MPDecimal, SQLite, Python, libxcrypt, Util-linux y E2fsprogs. La presencia de estos componentes no significa que todos hayan sido compilados durante KRN-009; su procedencia se debe interpretar según los registros disponibles.

## 4. Resultados de pruebas

Los siguientes resultados corresponden a registros concretos de ejecución:

| Paquete | Pruebas aprobadas | Omitidas | Fallidas |
|---|---:|---:|---:|
| GMP | 22 | 0 | 0 |
| MPFR | 198 | 0 | 0 |
| MPC | 75 | 0 | 0 |
| Automake (repetición de casos) | 26 | 0 | 0 |
| Findutils (ejecución final registrada) | 26 | 3 | 0 |
| D-Bus | 6 de 6 | 0 | 0 |
| Procps-ng | 8 | 0 | 0 |
| Man-DB | 12 | 0 | 0 |
| Libtool | 4 | 2 | 0 |

DejaGNU registró 300 aprobaciones esperadas en el resumen de su última ejecución consultada. p11-kit terminó sin fallos reportados. También se conservaron registros de pruebas de KBD, File, libpipeline y Psmisc.

### 4.1 Pruebas con incidencias o resultados parciales

- **Systemd:** la ejecución de pruebas presentó fallos relacionados con restricciones de permisos, capacidades y aislamiento del entorno. No se considera que la suite completa haya pasado.
- **Texinfo:** 127 pruebas registradas: 79 aprobadas, 42 omitidas y 6 fallidas. Los fallos se asociaron a la disponibilidad de la configuración regional inglesa.
- **Tcl:** la mayoría de las pruebas principales se ejecutaron, pero se registró un fallo y algunas pruebas opcionales no pudieron ejecutarse por ausencia de bibliotecas externas.
- **Vim:** la compilación e instalación se completaron, pero algunas pruebas automatizadas fallaron o fueron inestables. Se verificó su funcionamiento mediante una prueba funcional básica de edición y guardado.
- **Automake:** la ejecución completa de pruebas se interrumpió por problemas del entorno. Los seis casos que habían fallado se ejecutaron nuevamente y pasaron en la repetición.
- **Expect:** las pruebas necesitaron un segundo intento después de habilitar correctamente `/dev/pts` en el entorno chroot.

Estos resultados se documentan para distinguir entre instalación exitosa y aprobación completa de las pruebas.

## 5. Verificación del sistema

Se verificó la disponibilidad y funcionamiento de herramientas y componentes instalados, entre ellos:

- Herramientas de compilación y construcción.
- Utilidades de búsqueda, edición y administración de archivos.
- Bibliotecas matemáticas GMP, MPFR y MPC.
- Herramientas de documentación y manuales.
- Herramientas de administración de procesos.
- Componentes de D-Bus y systemd.
- Utilidades de teclado.
- Herramientas de administración de sistemas de archivos y volúmenes.
- Herramientas de red disponibles en el entorno.

También se comprobó la compilación y ejecución de programas de prueba en C y C++ dentro del entorno LFS.

## 6. Evidencias

Los registros originales se conservaron en:

`docs/lfs/krn-009/registros/`

La carpeta contiene registros de configuración, compilación, instalación y pruebas. Entre ellos se encuentran los correspondientes a GMP, MPFR, MPC, Automake, Findutils, D-Bus, Expect, DejaGNU, Man-DB, Procps-ng, Systemd, Tcl, Texinfo, Vim y otros paquetes.

El diagnóstico inicial de la imagen base se conserva en los archivos de evidencia anteriores de esta carpeta. Ese diagnóstico representa el estado inicial observado y no debe confundirse con el estado posterior al trabajo de construcción.

## 7. Limitaciones

- Algunos paquetes ya estaban presentes en la imagen base recibida y no se atribuyen automáticamente a la construcción de KRN-009.
- No todas las suites de pruebas terminaron sin errores.
- Algunas pruebas dependen de permisos, dispositivos virtuales, configuraciones regionales o bibliotecas externas que no estaban disponibles inicialmente.
- Los resultados de cada paquete deben interpretarse individualmente y no como una aprobación global de todo LFS.

## 8. Conclusión

Durante KRN-009 se trabajó en la construcción, instalación y verificación de distintos paquetes finales y dependencias del entorno LFS 13.1-systemd. Se completaron compilaciones e instalaciones importantes y se obtuvieron resultados satisfactorios en varias suites de pruebas, especialmente en GMP, MPFR, MPC, D-Bus, Procps-ng y Man-DB.

También se identificaron y documentaron limitaciones en las pruebas de algunos paquetes, sin presentar esos resultados como éxitos completos. Los registros conservados permiten revisar las ejecuciones y respaldan el trabajo realizado.

Con esto se deja documentado el avance de KRN-009 y las evidencias disponibles para su revisión e integración con el resto del proyecto ONYX OS.
