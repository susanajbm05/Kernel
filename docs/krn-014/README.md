# ONYX OS - KRN-014

## Responsable
Kristal Betancourth

## Objetivo
Verificar la integración de los servicios D-Bus, Udev y Logind en el sistema operativo ONYX, utilizando el entorno Linux From Scratch (LFS).

## Trabajo realizado
- Verificación de los componentes de D-Bus, Udev y Logind.
- Creación de un script de verificación.
- Comprobación de las versiones instaladas.
- Revisión de las unidades de systemd y sus dependencias de arranque.
- Recopilación de evidencias técnicas.

## Resultados obtenidos
- D-Bus: versión 1.16.2.
- Udev: versión 261.
- Systemd y Logind: versión 261.2.
- Componentes faltantes según el script: 0.
- Código de salida del script: 0.

Las unidades verificadas presentan el estado `static` y cuentan con enlaces de dependencia en los targets correspondientes de systemd. Esto no demuestra que los servicios estén activos.

## Script de verificación
Desde la raíz del repositorio, ejecutar:

```bash
sudo bash scripts/krn-014/verificar-servicios.sh /mnt/lfs
```

## Observaciones
Durante la consulta de la versión de Udev se presentó el mensaje:

```text
Failed to open /etc/udev/udev.conf: Function not implemented
```

El archivo de configuración existe y el comando mostró la versión 261 con código de salida 0. La causa de la advertencia queda pendiente de investigación.

## Limitaciones
El disco LFS se encuentra montado en modo de solo lectura. El directorio `/boot` está vacío y no se encontró el archivo `/etc/fstab`. No se comprobó el funcionamiento de los servicios durante un arranque independiente de ONYX.

## Evidencias
Se recopilaron 14 archivos de evidencias en `docs/krn-014/evidencias/`, correspondientes a la verificación de componentes, versiones, configuraciones, dependencias y condiciones de arranque.

## Conclusión
Se verificó satisfactoriamente la presencia de los componentes comprobados de D-Bus, Udev y Logind, así como sus unidades y enlaces de dependencia. La validación funcional de los servicios queda pendiente de un entorno de arranque operativo.
