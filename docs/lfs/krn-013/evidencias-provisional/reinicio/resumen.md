# Resumen de validación KRN-013

Generado por `analizar-evidencia.py`. Solo se marca **CONFIRMADO** cuando la evidencia contiene la línea `[OK]` correspondiente.

## Ejecuciones

| Fase | Fecha | Boot ID | Interfaz | Código | Aprobadas | Fallos | Pendientes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| reinicio | 2026-12-10T21:45:12-06:00 | `526c9eb7-111` | enp0s3 | 2 | 19 | 1 | 0 |

## Criterios

| # | Criterio | Arranque | Reinicio | Evidencia |
| ---: | --- | --- | --- | --- |
| 1 | systemd-networkd y systemd-resolved activos | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: contexto: systemd-networkd.service active=active; contexto: systemd-resolved.service active=active |
| 2 | IPv4 por DHCP con concesión válida | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: [OK] Concesión DHCP IPv4 presente y dirección asignada a enp0s3.; [OK] La interfaz enp0s3 tiene IPv4 asignada. |
| 3 | Ruta predeterminada establecida | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: [OK] Interfaz con ruta por defecto: enp0s3.; [OK] El kernel calcula una ruta IPv4 de salida. |
| 4 | /etc/resolv.conf enlazado al stub correcto | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: [OK] /etc/resolv.conf enlaza al stub de systemd-resolved esperado. |
| 5 | DNS efectivos por interfaz y de DHCP | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: [OK] resolvectl muestra servidores DNS configurados (revisar origen por enlace).; [OK] DNS entregados por DHCP presentes en los DNS efectivos de enp0s3. |
| 6 | Resolución con resolvectl query y getent | PENDIENTE | CONFIRMADO | Arranque: Sin ejecución de arranque. / Reinicio: [OK] resolvectl resuelve example.com.; [OK] getent hosts example.com resuelve por NSS.; [OK] getent hosts localhost resuelve. |
| 7 | Conectividad y configuración tras reiniciar | — | — | PENDIENTE: Falta una de las dos ejecuciones (arranque y reinicio). |

## Conclusión

**VERIFICACIÓN GLOBAL CON FALLOS / PERSISTENCIA PENDIENTE**

No se debe marcar KRN-013 como aprobada. Revisa los criterios en estado PENDIENTE o NO CONFIRMADO y adjunta la evidencia que falte.

Códigos del verificador: reinicio=2.

Resultado del análisis: `2`.
