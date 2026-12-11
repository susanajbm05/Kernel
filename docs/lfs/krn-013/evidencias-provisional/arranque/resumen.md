# Resumen de validación KRN-013

Generado por `analizar-evidencia.py`. Solo se marca **CONFIRMADO** cuando la evidencia contiene la línea `[OK]` correspondiente.

## Ejecuciones

| Fase | Fecha | Boot ID | Interfaz | Código | Aprobadas | Fallos | Pendientes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| arranque | 2026-12-10T21:44:42-06:00 | `5d89dfed-a64` | enp0s3 | 0 | 20 | 0 | 0 |

## Criterios

| # | Criterio | Arranque | Reinicio | Evidencia |
| ---: | --- | --- | --- | --- |
| 1 | systemd-networkd y systemd-resolved activos | CONFIRMADO | PENDIENTE | Arranque: contexto: systemd-networkd.service active=active; contexto: systemd-resolved.service active=active / Reinicio: Sin ejecución de reinicio. |
| 2 | IPv4 por DHCP con concesión válida | CONFIRMADO | PENDIENTE | Arranque: [OK] Concesión DHCP IPv4 presente y dirección asignada a enp0s3.; [OK] La interfaz enp0s3 tiene IPv4 asignada. / Reinicio: Sin ejecución de reinicio. |
| 3 | Ruta predeterminada establecida | CONFIRMADO | PENDIENTE | Arranque: [OK] Interfaz con ruta por defecto: enp0s3.; [OK] El kernel calcula una ruta IPv4 de salida. / Reinicio: Sin ejecución de reinicio. |
| 4 | /etc/resolv.conf enlazado al stub correcto | CONFIRMADO | PENDIENTE | Arranque: [OK] /etc/resolv.conf enlaza al stub de systemd-resolved esperado. / Reinicio: Sin ejecución de reinicio. |
| 5 | DNS efectivos por interfaz y de DHCP | CONFIRMADO | PENDIENTE | Arranque: [OK] resolvectl muestra servidores DNS configurados (revisar origen por enlace).; [OK] DNS entregados por DHCP presentes en los DNS efectivos de enp0s3. / Reinicio: Sin ejecución de reinicio. |
| 6 | Resolución con resolvectl query y getent | CONFIRMADO | PENDIENTE | Arranque: [OK] resolvectl resuelve example.com.; [OK] getent hosts example.com resuelve por NSS.; [OK] getent hosts localhost resuelve. / Reinicio: Sin ejecución de reinicio. |
| 7 | Conectividad y configuración tras reiniciar | — | — | PENDIENTE: Falta una de las dos ejecuciones (arranque y reinicio). |

## Conclusión

**PENDIENTE**

No se debe marcar KRN-013 como aprobada. Revisa los criterios en estado PENDIENTE o NO CONFIRMADO y adjunta la evidencia que falte.

Códigos del verificador: arranque=0.

Resultado del análisis: `3`.
