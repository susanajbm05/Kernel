"""Pruebas de la preparación offline de KRN-015."""

import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock

import graficos_lfs as gr


def escribir(ruta, contenido, modo=0o644):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    os.chmod(ruta, modo)


CONFIG_BASE = """\
CONFIG_DRM=y
CONFIG_DRM_KMS_HELPER=y
CONFIG_DRM_FBDEV_EMULATION=y
CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_DRM_I915=y
CONFIG_DRM_VMWGFX=y
CONFIG_DRM_SIMPLEDRM=y
# CONFIG_DRM_AMDGPU is not set
# CONFIG_DRM_NOUVEAU is not set
CONFIG_INPUT=y
CONFIG_INPUT_EVDEV=y
CONFIG_INPUT_KEYBOARD=y
CONFIG_INPUT_MOUSE=y
CONFIG_HID=y
CONFIG_USB_HID=y
"""


def crear_raiz(base):
    raiz = Path(base)
    for nombre in ("etc", "etc/systemd", "etc/systemd/system", "etc/udev",
                   "etc/udev/rules.d", "etc/modules-load.d", "boot",
                   "usr", "usr/lib", "usr/lib/systemd", "usr/lib/systemd/system",
                   "usr/lib/udev", "usr/lib/udev/rules.d", "usr/lib/pkgconfig",
                   "usr/lib/dri", "usr/bin"):
        (raiz / nombre).mkdir(parents=True, exist_ok=True)
    escribir(raiz / "etc/hostname", "onyx\n")
    escribir(raiz / "etc/hosts",
             "127.0.0.1\tlocalhost\n127.0.1.1\tonyx\n"
             "::1\tip6-localhost ip6-loopback\n")
    escribir(raiz / "etc/passwd",
             "root:x:0:0:root:/root:/bin/bash\n"
             "kiara:x:1000:1000:Kiara:/home/kiara:/bin/bash\n")
    escribir(raiz / "etc/group",
             "root:x:0:\n"
             "video:x:12:kiara\n"
             "input:x:24:\n"
             "wheel:x:97:kiara\n"
             "kiara:x:1000:\n")
    escribir(raiz / "etc/os-release",
             'NAME="Linux From Scratch"\nVERSION_ID="13.1"\n'
             'PRETTY_NAME="Linux From Scratch 13.1-systemd"\n')
    escribir(raiz / "boot/config-7.1.8", CONFIG_BASE)
    escribir(raiz / "usr/lib/systemd/systemd", "")
    for unidad in gr.UNIDADES_GRAFICOS:
        escribir(raiz / "usr/lib/systemd/system" / unidad,
                 "[Unit]\nDescription=Prueba\n")
    for binario in gr.BINARIOS_SYSTEMD:
        escribir(raiz / "usr/lib/systemd" / binario, "")
    for herramienta in gr.HERRAMIENTAS:
        escribir(raiz / "usr/bin" / herramienta, "")
    for nombre in gr.LIBRERIAS_MESA_OBLIGATORIAS:
        escribir(raiz / "usr/lib" / nombre, "")
    escribir(raiz / "usr/lib/libGL.so.1", "")
    escribir(raiz / "usr/lib/dri/swrast_dri.so", "")
    escribir(raiz / "usr/lib/pkgconfig/egl.pc",
             "Name: egl\nDescription: EGL\nVersion: 25.2.5\n"
             "Libs: -L${libdir} -lEGL\n")
    escribir(raiz / "usr/lib/udev/rules.d/50-udev-default.rules",
             'SUBSYSTEM=="drm", GROUP="video"\n')
    escribir(raiz / "usr/lib/udev/rules.d/70-uaccess.rules",
             'SUBSYSTEM=="drm", TAG+="uaccess"\n'
             'SUBSYSTEM=="input", TAG+="uaccess"\n')
    escribir(raiz / "usr/lib/udev/rules.d/73-seat-late.rules",
             'TAG=="uaccess", ENV{ID_SEAT}="seat0", '
             'RUN{builtin}+="uaccess"\n')
    return raiz


def opciones(**cambios):
    valores = dict(
        usuario=None,
        config_kernel=None,
        requiere_version=True,
        requiere_mesa=True,
        cargar_modulos=True,
    )
    valores.update(cambios)
    return gr.Opciones(**valores)


class Base(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.raiz = crear_raiz(self.temporal.name)
        self.opts = opciones()

    def tearDown(self):
        self.temporal.cleanup()

    def plan(self, **cambios):
        return gr.planificar(self.raiz, opciones(**cambios))

    def aplicar(self, plan=None, **cambios):
        plan = plan or self.plan(**cambios)
        self.assertEqual(plan.bloqueos, [])

        def validar():
            final = gr.planificar(self.raiz, opciones(**cambios))
            self.assertEqual(final.bloqueos, [])
            self.assertEqual(final.cambios, {})
            self.assertEqual(final.directorios, [])

        return gr.aplicar(self.raiz, plan, "uuid-de-prueba", lambda: None, validar)


class Planificacion(Base):
    def test_plan_limpio(self):
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertIn(gr.REGLAS_UDEV, plan.cambios)
        self.assertEqual(plan.hostname, "onyx")
        self.assertIn("CONFIG_DRM_I915", plan.controladores)
        self.assertEqual(plan.mesa["version"], "25.2.5")

    def test_plan_no_escribe(self):
        plan = self.plan()
        self.assertTrue(plan.cambios)
        self.assertFalse((self.raiz / gr.REGLAS_UDEV).exists())

    def test_contenido_regla_udev(self):
        plan = self.plan()
        contenido = plan.cambios[gr.REGLAS_UDEV].datos.decode()
        self.assertIn('SUBSYSTEM=="drm"', contenido)
        self.assertIn('KERNEL=="card[0-9]*"', contenido)
        self.assertIn('KERNEL=="renderD[0-9]*"', contenido)
        self.assertIn('SUBSYSTEM=="input"', contenido)
        self.assertIn('TAG+="uaccess"', contenido)

    def test_sin_modules_load_si_todo_es_integrado(self):
        plan = self.plan()
        self.assertEqual(plan.modulos, [])
        self.assertNotIn(gr.MODULOS, plan.cambios)
        self.assertTrue(any("no se necesita modules-load" in m for m in plan.info))

    def test_modules_load_con_modulos(self):
        config = CONFIG_BASE.replace("CONFIG_DRM_I915=y", "CONFIG_DRM_I915=m")
        config = config.replace("CONFIG_DRM_VMWGFX=y", "CONFIG_DRM_VMWGFX=m")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertEqual(plan.modulos, ["i915", "vmwgfx"])
        self.assertIn(gr.MODULOS, plan.cambios)
        contenido = plan.cambios[gr.MODULOS].datos.decode()
        self.assertIn("i915\n", contenido)
        self.assertIn("vmwgfx\n", contenido)

    def test_no_modules_load_opcion(self):
        config = CONFIG_BASE.replace("CONFIG_INPUT_EVDEV=y", "CONFIG_INPUT_EVDEV=m")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan(cargar_modulos=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertEqual(plan.modulos, ["evdev"])
        self.assertNotIn(gr.MODULOS, plan.cambios)
        self.assertTrue(any("--no-modules-load" in m for m in plan.mensajes))

    def test_solo_virtual_avisa(self):
        config = CONFIG_BASE.replace("CONFIG_DRM_I915=y\n", "")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("solo incluye controladores gráficos virtuales" in m
                            for m in plan.mensajes))

    def test_render_ausente_avisa(self):
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("grupo render no existe" in m for m in plan.mensajes))

    def test_usuario_fuera_de_grupos_avisa(self):
        plan = self.plan(usuario="kiara")
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("no pertenece al grupo input" in m for m in plan.mensajes))

    def test_usuario_en_grupo_video(self):
        plan = self.plan(usuario="kiara")
        self.assertTrue(any("pertenece al grupo video" in m for m in plan.info))

    def test_usuario_desconocido_bloquea(self):
        plan = self.plan(usuario="nadie")
        self.assertTrue(any("no existe en /etc/passwd" in b for b in plan.bloqueos))

    def test_sin_dri_avisa(self):
        (self.raiz / "usr/lib/dri/swrast_dri.so").unlink()
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("No se encontraron controladores DRI" in m
                            for m in plan.mensajes))

    def test_version_estricta(self):
        (self.raiz / "etc/os-release").unlink()
        plan = self.plan()
        self.assertTrue(any("No hay marcador" in b for b in plan.bloqueos))

    def test_version_solo_avisa(self):
        (self.raiz / "etc/os-release").unlink()
        plan = self.plan(requiere_version=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("No hay marcador" in m for m in plan.mensajes))

    def test_version_contradictoria(self):
        escribir(self.raiz / "etc/os-release",
                 'NAME="Linux From Scratch"\nVERSION_ID="12.0"\n')
        plan = self.plan()
        self.assertTrue(any("13.1" in b for b in plan.bloqueos))

    def test_config_explicita(self):
        alternativa = self.raiz / "boot" / "config-manual"
        escribir(alternativa, CONFIG_BASE.replace(
            "CONFIG_DRM_VMWGFX=y", "# CONFIG_DRM_VMWGFX is not set"))
        plan = self.plan(config_kernel=str(alternativa))
        self.assertEqual(plan.bloqueos, [])
        self.assertEqual(plan.kernel, str(alternativa))


class Bloqueos(Base):
    def test_falta_drm(self):
        config = CONFIG_BASE.replace("CONFIG_DRM=y", "# CONFIG_DRM is not set")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertTrue(any("CONFIG_DRM" in b for b in plan.bloqueos))

    def test_falta_evdev(self):
        config = CONFIG_BASE.replace(
            "CONFIG_INPUT_EVDEV=y", "# CONFIG_INPUT_EVDEV is not set")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertTrue(any("CONFIG_INPUT_EVDEV" in b for b in plan.bloqueos))

    def test_sin_controlador(self):
        config = CONFIG_BASE
        for simbolo in gr.CONTROLADORES_DRM:
            config = config.replace(f"{simbolo}=y\n", "")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertTrue(any("ningún controlador DRM/KMS" in b for b in plan.bloqueos))

    def test_sin_config_kernel(self):
        (self.raiz / "boot/config-7.1.8").unlink()
        plan = self.plan()
        self.assertTrue(any("No se encontró /boot/config" in b for b in plan.bloqueos))

    def test_falta_mesa_bloquea_al_aplicar(self):
        (self.raiz / "usr/lib/libEGL.so.1").unlink()
        plan = self.plan()
        self.assertTrue(any("Mesa EGL" in b for b in plan.bloqueos))

    def test_falta_mesa_avisa_sin_requisito(self):
        (self.raiz / "usr/lib/libEGL.so.1").unlink()
        plan = self.plan(requiere_mesa=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("Mesa EGL" in m for m in plan.mensajes))

    def test_falta_grupo_video(self):
        escribir(self.raiz / "etc/group",
                 "root:x:0:\ninput:x:24:\nkiara:x:1000:\n")
        plan = self.plan()
        self.assertTrue(any("grupo video" in b for b in plan.bloqueos))

    def test_falta_grupo_input(self):
        escribir(self.raiz / "etc/group",
                 "root:x:0:\nvideo:x:12:kiara\nkiara:x:1000:\n")
        plan = self.plan()
        self.assertTrue(any("grupo input" in b for b in plan.bloqueos))

    def test_regla_posterior_bloquea(self):
        escribir(self.raiz / "etc/udev/rules.d/99-otra.rules",
                 'SUBSYSTEM=="drm", MODE="0666"\n')
        plan = self.plan()
        self.assertTrue(any("99-otra.rules" in b for b in plan.bloqueos))

    def test_regla_anterior_avisa(self):
        escribir(self.raiz / "etc/udev/rules.d/10-otra.rules",
                 'SUBSYSTEM=="input", GROUP="input"\n')
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("10-otra.rules" in m for m in plan.mensajes))

    def test_regla_base_no_avisa(self):
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("Regla base de systemd" in m for m in plan.info))
        self.assertFalse(any("70-uaccess.rules" in m for m in plan.mensajes))

    def test_falta_udevd(self):
        (self.raiz / "usr/lib/systemd/system/systemd-udevd.service").unlink()
        plan = self.plan()
        self.assertTrue(any("systemd-udevd.service" in b for b in plan.bloqueos))

    def test_falta_logind(self):
        (self.raiz / "usr/lib/systemd/systemd-logind").unlink()
        plan = self.plan()
        self.assertTrue(any("systemd-logind" in b for b in plan.bloqueos))

    def test_falta_binario_udevd(self):
        (self.raiz / "usr/lib/systemd/systemd-udevd").unlink()
        plan = self.plan()
        self.assertTrue(any("systemd-udevd" in b for b in plan.bloqueos))

    def test_usuario_invalido(self):
        with self.assertRaises(gr.Bloqueo):
            gr.planificar(self.raiz, opciones(usuario="mal nombre"))


class Aplicacion(Base):
    def test_aplicar_y_idempotencia(self):
        respaldo = self.aplicar()
        self.assertTrue(respaldo.name.startswith(".krn-015-respaldo-"))
        self.assertTrue((respaldo / "manifiesto.json").is_file())
        self.assertTrue((self.raiz / gr.REGLAS_UDEV).is_file())
        self.assertIn('TAG+="uaccess"', (self.raiz / gr.REGLAS_UDEV).read_text())
        final = gr.planificar(self.raiz, self.opts)
        self.assertEqual(final.bloqueos, [])
        self.assertEqual(final.cambios, {})
        self.assertEqual(final.directorios, [])

    def test_aplicar_con_modulos(self):
        config = CONFIG_BASE.replace("CONFIG_DRM_I915=y", "CONFIG_DRM_I915=m")
        escribir(self.raiz / "boot/config-7.1.8", config)
        self.aplicar()
        self.assertTrue((self.raiz / gr.MODULOS).is_file())
        self.assertIn("i915", (self.raiz / gr.MODULOS).read_text())

    def test_manifiesto_con_hashes(self):
        respaldo = self.aplicar()
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        entradas = {entrada["ruta"]: entrada for entrada in manifiesto["archivos"]}
        entrada = entradas[gr.REGLAS_UDEV]
        digest = hashlib.sha256((self.raiz / gr.REGLAS_UDEV).read_bytes()).hexdigest()
        self.assertEqual(entrada["sha256_aplicado"], digest)
        self.assertEqual(entrada["modo_aplicado"], "0644")
        self.assertEqual(manifiesto["incidencia"], gr.INCIDENCIA)
        self.assertEqual(manifiesto["kernel"], "/boot/config-7.1.8")

    def test_modos_de_archivos(self):
        self.aplicar()
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE((self.raiz / gr.REGLAS_UDEV).stat().st_mode),
                             0o644)

    def test_aplicar_sin_mesa_con_permiso(self):
        (self.raiz / "usr/lib/libEGL.so.1").unlink()
        respaldo = self.aplicar(requiere_mesa=False)
        self.assertTrue(respaldo.is_dir())
        self.assertTrue((self.raiz / gr.REGLAS_UDEV).is_file())

    def test_reversion_ante_fallo(self):
        config = CONFIG_BASE.replace("CONFIG_DRM_I915=y", "CONFIG_DRM_I915=m")
        escribir(self.raiz / "boot/config-7.1.8", config)
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        original = gr.escribir_archivo

        def fallar(ruta, cambio):
            if ruta.name == "onyx-graficos.conf":
                raise OSError("fallo inyectado")
            return original(ruta, cambio)

        with mock.patch.object(gr, "escribir_archivo", side_effect=fallar):
            with self.assertRaises(gr.Bloqueo):
                gr.aplicar(self.raiz, plan, "uuid", lambda: None, lambda: None)
        self.assertFalse((self.raiz / gr.REGLAS_UDEV).exists())
        self.assertFalse((self.raiz / gr.MODULOS).exists())
        self.assertTrue(list(self.raiz.glob(".krn-015-respaldo-*")))


if __name__ == "__main__":
    unittest.main()
