# Resultados de verificación de KRN-013

Fecha de la revisión histórica del paquete original: 2026-12-07.

## Entorno

| Elemento | Valor |
| --- | --- |
| Anfitrión | Windows, PowerShell 7 |
| Python | 3.13.14 |
| Bash de pruebas | Git Bash 5.2.37 (x86_64-pc-msys) |
| Destino previsto | LFS 13.1-systemd, systemd 261.2 |
| VM / VDI | No montados en esta revisión |
| Raíces de prueba | Directorios temporales |

## Resultados

| Verificación | Resultado |
| --- | --- |
| `python -B -m unittest -v test_red_lfs.py` | **37 pruebas aprobadas**, código 0. |
| `python -m py_compile red_lfs.py` | Código 0. |
| `bash -n` sobre los seis scripts `.sh` | Código 0. |
| Simulación sobre raíz temporal | Plan completo, sin escrituras. |
| Aplicación sobre raíz temporal | Archivos, enlaces y directorios creados. |
| Segunda simulación tras aplicar | Sin cambios; idempotencia. |
| Respaldo y manifiesto | Copias `0600`, SHA-256 y metadatos verificados. |
| Reversión ante fallo inyectado | Archivos nuevos retirados y `resolv.conf` regular restaurado. |

Salida resumida de la suite:

```text
Ran 37 tests in 2.889s

OK
```

## Cobertura de las pruebas

- Planificación de `/etc/systemd/network/10-onyx-dhcp.network`,
  `resolved.conf.d`, `timesyncd.conf.d`, `/etc/resolv.conf`,
  `/etc/localtime` y `/etc/adjtime`.
- `[Match] Type=ether` por defecto y `Name=` con interfaz explícita.
- DNS y NTP personalizados; dominios de búsqueda.
- Habilitación de networkd, resolved y timesyncd con `WantedBy`, `Also` y
  `Alias`; exclusión correcta de logind y journald; `dbus.socket` si existe.
- Journal persistente, `Storage=persistent` y su modo `2755`.
- Bloqueo por unidad ausente, cuenta de servicio ausente, grupo
  `systemd-journal` ausente, NSS sin `resolve`, `resolve` después de `dns`,
  zona inexistente, hostname distinto, `/etc` enlazado y conflicto de
  `.network` posterior.
- Aviso, no bloqueo, ante un `.network` anterior y un drop-in anterior.
- Bloqueo ante un drop-in posterior de DNS/NTP.
- Enlaces absolutos `/lib` y `/usr/lib` equivalentes.
- Respaldo de un `/etc/resolv.conf` regular y su restauración.
- Manifiesto con SHA-256 y modos aplicados.
- Reversión tras fallo en la segunda escritura.
- Parser de `[Install]` con continuación de línea y múltiples destinos.

## Lo que no cubren estas pruebas

- Montajes ext4 reales, `flock`, `chown`, `fsync` de directorios y
  `systemd` como PID 1.
- Existencia real de las unidades y binarios en la copia de Kiara.
- DHCP, ruta, DNS, NTP, cortafuegos o NAT de VirtualBox.
- Inicio de sesión y activación D-Bus de logind/timedated.
- Persistencia del journal después de reiniciar.

Esas comprobaciones están en [validacion.md](validacion.md) y en
`verificar-postarranque.sh`. Quedan pendientes de la ejecución en la copia real.

## Reproducción

```bash
cd scripts/krn-013
sudo python3 -B -m unittest -v test_red_lfs.py
python3 -m py_compile red_lfs.py
for script in *.sh; do bash -n "$script" || exit; done
```

En Windows, la suite se ejecutó con `python -B -m unittest -v`; las pruebas
omiten las comprobaciones de `chown` y de bits POSIX, que solo tienen sentido
en Linux.

En Ubuntu Live, la reproducción contra la copia real requiere montar el
volumen y ejecutar los lanzadores documentados en
[integracion-kiara.md](integracion-kiara.md).

## Integración de las correcciones en Kernel

El 2026-12-09 Tegucigalpa se ejecutaron estos controles sobre los archivos
integrados en `scripts/krn-013/`.

| Control | Resultado |
| --- | --- |
| `python3 -B -m unittest discover -s scripts/krn-013 -p test_red_lfs.py -v` | 41 de 41 aprobadas en Ubuntu WSL con Python 3.14.4. |
| Misma suite con Python 3.13.14 en Windows | 34 aprobadas y 7 errores por falta de privilegio para crear enlaces simbólicos (WinError 1314). |
| `bash -n` con Git Bash 5.3.15 | Seis scripts aprobados. |
| `git diff --check` y `git diff --cached --check` | Código 0. |
| Verificador con comandos simulados y archivos temporales | Códigos 0 con todo aprobado, 2 con fallos, 3 con solo pendientes y 2 con fallos y pendientes. |

Las regresiones cubren bloqueo por un `.network` coincidente anterior y
aviso por uno posterior, acumulación DNS, reinicio de listas mediante
asignación vacía y reposición posterior de valores, incluidos
`FallbackDNS` y `Domains`.

## Validación pendiente en ONYX real

Ejecutar `sudo bash scripts/krn-013/verificar-postarranque.sh` tras el
arranque y repetirlo tras reiniciar. Guardar ambas salidas y sus códigos
de salida para documentar DHCP, ruta, DNS, conectividad, NTP, servicios
de administración y persistencia del journal. Queda pendiente la evidencia
de ambas ejecuciones.

## Revisión del supervisor en la rama del PR #10

El parche aplicó limpiamente sobre `e836f1c717cbbb083c258305af9226df6d619e68`.
El resultado coincide con los tres archivos del ZIP al normalizar los
finales de línea. La integración añadió regresiones para claves
repetidas, tipo desconocido con nombre explícito y patrones de tipo.
Las pruebas de aplicación de la suite escribieron en directorios temporales.

| Control ejecutado | Resultado |
| --- | --- |
| `python3 -B -m unittest discover -s scripts/krn-013 -p test_red_lfs.py -v` en Ubuntu WSL con Python 3.14.4 | 55 de 55 aprobadas. |
| `bash -n` para cada uno de los seis scripts en Ubuntu WSL | 6 de 6 aprobados. |
| `git diff --check` y `git diff --cached --check` | Código 0. |
| Simulación completa del verificador con comandos y archivos temporales | 9 de 9 escenarios aprobados. |

| Escenario del verificador | Código observado |
| --- | --- |
| Todo aprobado | 0 |
| Fallo de resolución, con o sin comprobaciones pendientes | 2 |
| IPv4 del lease distinta de la asignada | 2 |
| Lease ausente, lease sin DNS o DNS del lease distinto del DNS efectivo | 3 |
| Consulta DNS por enlace fallida o archivo .network imposible de identificar | 3 |

La simulación confirmó la separación del DNS global, el DNS efectivo del
enlace, el DNS declarado en `[Network]` y el del lease DHCP verificado.
La coincidencia de direcciones permite correlacionar las fuentes.

**La aplicación sobre LFS no está autorizada.** La conectividad real y la
persistencia tras reiniciar ONYX siguen pendientes. Las dos ejecuciones
de solo lectura y su evidencia se detallan en [validacion.md](validacion.md).

## Revalidación documental del PR #10

Se repitió la suite completa en Ubuntu WSL con Python 3.14.4. Pasaron
**55 de 55 pruebas**. Los seis scripts pasaron `bash -n` en Git Bash
5.3.15 y `git diff --check` terminó con código 0.

La evidencia de ONYX real queda pendiente de Alejandra. Debe incluir
la salida y el código del verificador tras el arranque y tras reiniciar.
La aplicación sobre LFS sigue sin autorización.
