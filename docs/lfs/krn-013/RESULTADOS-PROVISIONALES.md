# Resultados provisionales de KRN-013

**Fecha:** 2026-12-11 (UTC)
**Entorno:** VM provisional `ONYX-PROVISIONAL` (VirtualBox 7.2.22)
**Sistema:** Ubuntu 24.04.5 LTS cloud image, kernel `6.8.0-147-generic`
**No es ONYX LFS.** Esta corrida valida el procedimiento y el comportamiento de
`systemd-networkd`/`systemd-resolved` en un entorno systemd equivalente, mientras
la ISO/VDI real de ONYX no está disponible.

> **Veredicto:** los siete criterios de red están confirmados en ambas fases.
> El arranque devolvió `0`. El reinicio devolvió `2` únicamente porque el
> verificador se ejecutó antes de que `systemd-timesyncd` completara la
> sincronización. La red, DHCP, ruta, DNS y resolución sí quedaron confirmados
> tras el reinicio. KRN-013 **no se cierra** con evidencia provisional.

## Ejecuciones

| Fase | Fecha | Boot ID | Código | Aprobadas | Fallos | Pendientes |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| arranque | 2026-12-10T21:44:42-06:00 | `5d89dfed-a64e-499d-ae66-5798715af7c5` | **0** | 20 | 0 | 0 |
| reinicio | 2026-12-10T21:45:12-06:00 | `526c9eb7-1115-4cf8-97dd-b36a11f8ba02` | **2** | 19 | 1 | 0 |

Los Boot ID son distintos: hubo un reinicio real entre las dos ejecuciones.

## Criterios de red

| # | Criterio | Arranque | Reinicio | Evidencia |
| ---: | --- | --- | --- | --- |
| 1 | `systemd-networkd` y `systemd-resolved` activos | CONFIRMADO | CONFIRMADO | `active=active` para ambos en `contexto.txt`. |
| 2 | IPv4 por DHCP con concesión válida | CONFIRMADO | CONFIRMADO | `[OK] Concesión DHCP IPv4 presente...` y `[OK] La interfaz ... tiene IPv4 asignada`. |
| 3 | Ruta predeterminada | CONFIRMADO | CONFIRMADO | `[OK] Interfaz con ruta por defecto: enp0s3` y `[OK] El kernel calcula una ruta IPv4 de salida`. |
| 4 | `/etc/resolv.conf` | CONFIRMADO | CONFIRMADO | Enlace a `/run/systemd/resolve/stub-resolv.conf`. |
| 5 | DNS efectivos y de DHCP | CONFIRMADO | CONFIRMADO | DNS del lease coinciden con los DNS del enlace en `resolvectl`. |
| 6 | `resolvectl query` y `getent` | CONFIRMADO | CONFIRMADO | `resolvectl resuelve example.com`, `getent hosts example.com` y `localhost`. |
| 7 | Persistencia tras reiniciar | — | — | Boot ID distinto; criterios 1-6 confirmados en ambas fases; misma interfaz, IP, ruta y DNS. |

## Evidencia de red

| Dato | Arranque | Reinicio |
| --- | --- | --- |
| Interfaz | `enp0s3` | `enp0s3` |
| IPv4 | `10.0.2.15/24` | `10.0.2.15/24` |
| Ruta por defecto | `default via 10.0.2.2 dev enp0s3 proto dhcp` | Igual |
| Lease DHCP | `/run/systemd/netif/leases/2` | `/run/systemd/netif/leases/2` |
| `ADDRESS` del lease | `10.0.2.15` | `10.0.2.15` |
| `ROUTER` del lease | `10.0.2.2` | `10.0.2.2` |
| `SERVER_ADDRESS` | `10.0.2.2` | `10.0.2.2` |
| DNS del lease | `208.67.222.222 208.67.220.220` | Igual |
| `/etc/resolv.conf` | `-> /run/systemd/resolve/stub-resolv.conf` | Igual |
| `resolvectl dns` | `Link 2 (enp0s3): 208.67.222.222 208.67.220.220` | Igual |
| `getent hosts example.com` | Resuelve | Resuelve |

## Tiempo y NTP

En el arranque limpio el verificador confirmó:

```text
[OK] El reloj está sincronizado por NTP.
[OK] Zona horaria America/Tegucigalpa.
```

En el reinicio, el verificador se ejecutó antes de que `systemd-timesyncd`
completara la sincronización:

```text
[FALTA] timedatectl no reporta NTPSynchronized=yes.
[OK] Zona horaria America/Tegucigalpa.
```

No hubo fallos de DHCP, ruta, DNS ni resolución. La zona horaria y
`/etc/adjtime` (UTC) quedaron corregidos y ya no aparecen como pendientes.

## Conclusión

- **Red, DHCP, ruta, DNS y resolución:** confirmados en ambas fases.
- **Persistencia tras reinicio:** confirmada por Boot ID distinto y repetición de
  los criterios 1-6.
- **Verificación global:** el arranque devolvió `0`; el reinicio devolvió `2` por
  la comprobación NTP ejecutada demasiado pronto.
- **KRN-013:** no se cierra. Esta evidencia es **provisional** y no sustituye la
  corrida en la copia real de ONYX.

## Recomendación para la corrida real

Antes de ejecutar `verificar-postarranque.sh` tras el reinicio, esperar a que NTP
sincronice:

```bash
for i in $(seq 1 60); do
    [ "$(timedatectl show -p NTPSynchronized --value)" = yes ] && break
    sleep 2
done
timedatectl
sudo bash verificar-postarranque.sh
```

El kit `validar-red.sh` ya incorpora esa espera en la versión actualizada.

## Evidencia conservada

| Ruta | Contenido |
| --- | --- |
| `evidencias-provisional/arranque/` | Salida completa, código `0`, contexto, lease, resumen. |
| `evidencias-provisional/reinicio/` | Salida completa, código `2`, contexto, lease, resumen. |
| `evidencias-provisional/resumen-final.md` | Análisis conjunto de los siete criterios. |
| `evidencias-provisional/consola-arranque.txt` | Salida de consola de la primera fase. |
| `evidencias-provisional/consola-reinicio.txt` | Salida de consola de la segunda fase. |

## Reproducción

```bash
# En la VM provisional o en ONYX
sudo bash /root/KRN-013-validacion/validar-red.sh arranque
sudo systemctl reboot
sudo bash /root/KRN-013-validacion/validar-red.sh reinicio
```

```bash
# En el host
python analizar-evidencia.py \
  evidencias-provisional/arranque evidencias-provisional/reinicio
```

## Siguiente paso obligatorio

Repetir exactamente este procedimiento en la **copia real de ONYX LFS** cuando
esté disponible, con el verificador de la rama `KRN-013` (commit `0fb8dd0`) y
las capturas/identidad del VDI. Solo esa corrida puede cerrar KRN-013.
