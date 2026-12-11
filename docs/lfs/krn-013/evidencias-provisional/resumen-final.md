# Resumen de validación KRN-013

Generado por `analizar-evidencia.py`. Solo se marca **CONFIRMADO** cuando la evidencia contiene la línea `[OK]` correspondiente.

## Ejecuciones

| Fase | Fecha | Boot ID | Interfaz | Código | Aprobadas | Fallos | Pendientes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| arranque | 2026-12-10T21:44:42-06:00 | `5d89dfed-a64` | enp0s3 | 0 | 20 | 0 | 0 |
| reinicio | 2026-12-10T21:45:12-06:00 | `526c9eb7-111` | enp0s3 | 2 | 19 | 1 | 0 |

## Criterios

| # | Criterio | Arranque | Reinicio | Evidencia |
| ---: | --- | --- | --- | --- |
| 1 | systemd-networkd y systemd-resolved activos | CONFIRMADO | CONFIRMADO | contexto: systemd-networkd.service active=active; contexto: systemd-resolved.service active=active |
| 2 | IPv4 por DHCP con concesión válida | CONFIRMADO | CONFIRMADO | [OK] Concesión DHCP IPv4 presente y dirección asignada a enp0s3.; [OK] La interfaz enp0s3 tiene IPv4 asignada. |
| 3 | Ruta predeterminada establecida | CONFIRMADO | CONFIRMADO | [OK] Interfaz con ruta por defecto: enp0s3.; [OK] El kernel calcula una ruta IPv4 de salida. |
| 4 | /etc/resolv.conf enlazado al stub correcto | CONFIRMADO | CONFIRMADO | [OK] /etc/resolv.conf enlaza al stub de systemd-resolved esperado. |
| 5 | DNS efectivos por interfaz y de DHCP | CONFIRMADO | CONFIRMADO | [OK] resolvectl muestra servidores DNS configurados (revisar origen por enlace).; [OK] DNS entregados por DHCP presentes en los DNS efectivos de enp0s3. |
| 6 | Resolución con resolvectl query y getent | CONFIRMADO | CONFIRMADO | [OK] resolvectl resuelve example.com.; [OK] getent hosts example.com resuelve por NSS.; [OK] getent hosts localhost resuelve. |
| 7 | Conectividad y configuración tras reiniciar | — | — | CONFIRMADO: Boot ID distinto; interfaz enp0s3 -> enp0s3; criterios 1-6 confirmados tras reiniciar. |

## Conclusión

**RED CONFIRMADA / VERIFICACIÓN GLOBAL CON FALLOS**

Los siete criterios de red están confirmados, pero el verificador oficial devolvió 2. Revisa los fallos o pendientes que no forman parte de los siete criterios (por ejemplo NTP, zona horaria o journal). KRN-013 no se aprueba con este resultado.

Códigos del verificador: arranque=0, reinicio=2.

Resultado del análisis: `2`.
