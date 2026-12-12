# Resultados de verificación de KRN-015

Fecha de la revisión: 2026-12-09.

## Entorno

| Elemento | Valor |
| --- | --- |
| Anfitrión | Windows, PowerShell 7 |
| Python | 3.13.14 |
| Bash de pruebas | Git Bash 5.2.37 (x86_64-pc-msys) |
| Destino previsto | LFS 13.1-systemd, systemd 261.2, kernel 7.1.8 |
| VM / VDI | No montados en esta revisión |
| Raíces de prueba | Directorios temporales |
| Construcción de Mesa | No ejecutada en esta revisión |

## Resultados

| Verificación | Resultado |
| --- | --- |
| `python -B -m unittest -v test_graficos_lfs.py` | **37 pruebas aprobadas**, código 0. |
| `python -m py_compile graficos_lfs.py` | Código 0. |
| `bash -n` sobre los siete scripts `.sh` | Código 0. |
| Simulación sobre raíz temporal | Plan completo, sin escrituras. |
| Aplicación sobre raíz temporal | Regla udev y, si aplica, modules-load creados. |
| Segunda simulación tras aplicar | Sin cambios; idempotencia. |
| Respaldo y manifiesto | Copias `0600`, SHA-256 y metadatos verificados. |
| Reversión ante fallo inyectado | Regla y modules-load retirados; respaldo conservado. |

Salida resumida de la suite:

```text
Ran 37 tests in 2.492s

OK
```

## Cobertura de las pruebas

- Planificación de `/etc/udev/rules.d/70-onyx-graficos.rules` con `uaccess`
  para tarjetas, nodos de render y dispositivos de entrada.
- Ausencia de `modules-load` cuando todos los controladores están integrados.
- Creación de `modules-load` con módulos `i915`, `vmwgfx` y `evdev`, y orden
  estable.
- Opción `--no-modules-load`.
- Bloqueo por falta de `CONFIG_DRM`, `CONFIG_INPUT_EVDEV`, configuración de
  kernel o controlador DRM/KMS.
- Aviso cuando solo hay controladores virtuales.
- Detección de la versión de Mesa por `pkg-config`.
- Bloqueo al aplicar sin Mesa EGL; aviso cuando no se exige.
- Aviso por ausencia de controladores DRI.
- Bloqueo por falta de grupos `video` o `input`; aviso por `render`.
- Auditoría de pertenencia del usuario a `video`/`input`; bloqueo si la cuenta
  no existe; rechazo de nombres inválidos.
- Conflicto de regla udev posterior (bloqueo) y anterior (aviso).
- Reglas base de systemd reconocidas sin aviso.
- Bloqueo por falta de `systemd-udevd.service`, `systemd-logind.service` o sus
  binarios.
- Versión LFS 13.1 estricta, tolerante y contradictoria.
- Configuración de kernel explícita con `--kernel-config`.
- Respaldo con SHA-256, modos aplicados, idempotencia y reversión tras fallo en
  la segunda escritura.

## Lo que no cubren estas pruebas

- Montajes ext4 reales, `flock`, `chown`, `fsync` de directorios y
  `systemd` como PID 1.
- Existencia real de las unidades y binarios en la copia de Kiara.
- KMS, conectores, GPU, ACL uaccess y sesión gráfica reales.
- Construcción de Mesa: `meson`, `ninja`, dependencias BLFS y tarballs reales.
- Funcionamiento de KDE Plasma, Wayland, XWayland o aplicaciones 3D.

Esas comprobaciones están en [validacion.md](validacion.md) y en
`verificar-postarranque.sh`. Quedan pendientes de la ejecución en la copia real.

## Reproducción

```bash
cd KRN-015
sudo python3 -B -m unittest -v test_graficos_lfs.py
python3 -m py_compile graficos_lfs.py
for script in *.sh; do bash -n "$script" || exit; done
```

En Windows, la suite se ejecutó con `python -B -m unittest -v`; las pruebas
omiten las comprobaciones de `chown` y de bits POSIX, que solo tienen sentido
en Linux.

En Ubuntu Live, la reproducción contra la copia real requiere montar el
volumen y ejecutar los lanzadores documentados en
[integracion-kiara.md](integracion-kiara.md). La construcción de Mesa se
reproduce dentro del chroot con `construir-mesa.sh`.
