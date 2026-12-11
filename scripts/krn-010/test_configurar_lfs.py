"""Pruebas de planificación y transacciones con raíces temporales."""

from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import configurar_lfs as lfs


UUID = "12345678-abcd-4321-9876-123456789abc"


@unittest.skipUnless(os.name in {"nt", "posix"}, "Requiere sistema de archivos local.")
class Identidad(unittest.TestCase):
    def test_lsblk_informa_conflicto_sin_publicar_el_inventario(self):
        resultado = SimpleNamespace(
            returncode=1, stdout="inventario privado",
            stderr="lsblk: mutually exclusive arguments: --list --raw\n"
                   "lsblk: /dev/disk/by-label/privado\n",
        )
        with patch.object(lfs.subprocess, "run", return_value=resultado):
            with self.assertRaises(lfs.Bloqueo) as fallo:
                lfs.consultar("lsblk", "--list", "--raw")
        self.assertIn("código 1", str(fallo.exception))
        self.assertIn("mutually exclusive arguments: --list --raw", str(fallo.exception))
        self.assertNotIn("privado", str(fallo.exception))

    def test_lsblk_informa_causa_del_sistema_sin_mostrar_rutas(self):
        resultado = SimpleNamespace(returncode=1, stdout="",
                                    stderr="lsblk: /ruta/privada: Permission denied\n")
        with patch.object(lfs.subprocess, "run", return_value=resultado):
            with self.assertRaises(lfs.Bloqueo) as fallo:
                lfs.consultar("lsblk", "--raw")
        self.assertIn("Permission denied", str(fallo.exception))
        self.assertNotIn("/ruta/privada", str(fallo.exception))

    def test_uuid_explicito_llega_intacto_a_la_validacion_del_volumen(self):
        uuid = "01234567-89ab-cdef-0123-456789abcdef"
        base = Path(Path.cwd().anchor)
        raiz, dispositivo = base / "mnt/lfs-prueba", base / "dev/sdz9"
        argv = ["configurar", "--dry-run", "--root", str(raiz),
                "--device", str(dispositivo), "--uuid", uuid]
        with (patch.object(sys, "argv", argv), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(Path, "resolve", lambda ruta, strict: ruta),
              patch.object(lfs, "identidad", side_effect=lfs.Bloqueo("Volumen simulado")) as identidad):
            with self.assertRaisesRegex(lfs.Bloqueo, "Volumen simulado"):
                lfs.main()
            identidad.assert_called_once_with(raiz, dispositivo, uuid, "ro")
            argv[-1] = uuid + "\r"
            identidad.reset_mock()
            with self.assertRaisesRegex(lfs.Bloqueo, "UUID inválido"):
                lfs.main()
            identidad.assert_not_called()

    def test_identidad_coincidente_y_rechazo_de_uuid_duplicado_o_incorrecto(self):
        raiz = Path("/mnt/onyx")
        dispositivo = Path("/dev/sdb1")
        metadatos = {
            raiz: SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_dev=81, st_ino=2, st_uid=0),
            dispositivo: SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=81),
            Path("/"): SimpleNamespace(st_dev=80),
        }
        montaje = json.dumps({"filesystems": [{"target": str(raiz), "fsroot": "/",
            "fstype": "ext4", "maj:min": "8:1", "vfs-options": "ro,relatime",
            "fs-options": "ro,norecovery", "id": 12}]})
        superblock = f"UUID={UUID}\nTYPE=ext4\n"
        inventario = f"8:1 {UUID}\n"
        with (patch.object(Path, "stat", lambda ruta: metadatos[ruta]),
              patch.object(Path, "is_dir", lambda ruta: ruta == raiz),
              patch.object(os, "major", return_value=8, create=True),
              patch.object(os, "minor", return_value=1, create=True),
              patch.object(lfs, "consultar", side_effect=[montaje, "8:1\n", superblock, inventario,
                  montaje, "8:1\n", superblock, inventario + f"8:2 {UUID}\n",
                  montaje, "8:1\n", "UUID=otro\nTYPE=ext4\n"]) as consulta):
            self.assertEqual(lfs.identidad(raiz, dispositivo, UUID, "ro"), (81, 2, 12))
            consulta.assert_called_with("lsblk", "--noheadings", "--raw", "-o", "MAJ:MIN,UUID")
            with self.assertRaisesRegex(lfs.Bloqueo, "no es único"):
                lfs.identidad(raiz, dispositivo, UUID, "ro")
            with self.assertRaisesRegex(lfs.Bloqueo, "superblock"):
                lfs.identidad(raiz, dispositivo, UUID, "ro")


@unittest.skipUnless(os.name == "nt" or os.getuid() == 0,
                     "En Linux se necesita root para probar la propiedad real de las raíces temporales.")
class Configuracion(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        for carpeta in ("etc", "home", "bin", "sbin", "usr/lib/systemd"):
            (self.raiz / carpeta).mkdir(parents=True)
        self.archivo("usr/lib/systemd/systemd", "\x7fELF systemd simulado", 0o755)
        os.link(self.raiz / "usr/lib/systemd/systemd", self.raiz / "sbin/init")
        unidades = self.raiz / "usr/local/lib/systemd/system"
        unidades.mkdir(parents=True)
        self.archivo("usr/local/lib/systemd/system/multi-user.target", "[Unit]\n")
        self.archivo("usr/local/lib/systemd/system/sysinit.target", "[Unit]\n")
        (unidades / "default.target").symlink_to("multi-user.target")
        self.archivo("etc/lfs-release", "13.1-systemd\n")
        self.archivo("etc/passwd", "root:!:0:0:root:/root:/bin/bash\n")
        self.archivo("etc/group", "root::0:\n")
        self.archivo("etc/hosts", "127.0.0.1 localhost\n")
        self.archivo("etc/locale.conf", "LANG=es_HN.UTF-8\n")
        self.archivo("bin/bash", "binario de prueba\n", 0o755)

    def archivo(self, nombre, datos, modo=0o644):
        ruta = self.raiz / nombre
        ruta.write_bytes(datos.encode())
        ruta.chmod(modo)

    def estado(self):
        return {str(p.relative_to(self.raiz)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
                for p in (self.raiz / "etc").iterdir()}

    def aplicar_fixture(self, anteriores, cambios, hogar=None, verificar_resultado=lambda: None,
                       respaldar_todo=False):
        if os.name == "nt":
            # NTFS en Windows expone el bit de solo lectura, no los modos POSIX.
            cambios = {nombre: replace(archivo, modo=0o666) for nombre, archivo in cambios.items()}
        with redirect_stdout(io.StringIO()):
            lfs.aplicar(self.raiz, anteriores, cambios, hogar, UUID, lambda: None, verificar_resultado,
                        respaldar_todo=respaldar_todo)

    def test_dry_run_no_aplica_y_deja_el_arbol_intacto(self):
        inicial = self.estado()
        argumentos = ["configurar", "--dry-run", "--root", str(self.raiz),
                      "--device", str(self.raiz), "--uuid", UUID, "--hostname", "onyx"]
        with (patch.object(sys, "argv", argumentos), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(lfs, "identidad", return_value=(7, 11, 3)) as identidad,
              patch.object(lfs, "verificar_systemd"), patch.object(lfs, "verificar_locale"),
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO()) as salida):
            for modulo in ("systemd", "mymachines", "resolve", "myhostname"):
                (self.raiz / "usr/lib").mkdir(parents=True, exist_ok=True)
                self.archivo(f"usr/lib/libnss_{modulo}.so.2", "módulo de prueba")
            self.assertEqual(lfs.main(), 0)
        self.assertIn("[PLAN] Crear /etc/fstab.", salida.getvalue())
        self.assertEqual(identidad.call_args.args[-1], "ro")
        aplicar.assert_not_called()
        self.assertEqual(inicial, self.estado())
        self.assertFalse(list(self.raiz.glob(".krn-010-*")))

    def test_planea_solo_la_raiz_y_conserva_locale(self):
        originales, cambios, hogar, _ = lfs.planificar(self.raiz, UUID, "onyx", None)
        self.assertIsNone(originales["etc/fstab"])
        self.assertEqual(cambios["etc/fstab"].datos.decode().split(),
                         [f"UUID={UUID}", "/", "ext4", "defaults", "0", "1"])
        self.assertNotIn("etc/locale.conf", cambios)
        self.assertIsNone(hogar)
        self.assertIn(b"127.0.0.1 localhost", cambios["etc/hosts"].datos)

    def test_repeticion_sin_cambios_y_respaldo(self):
        anteriores, cambios, _, _ = lfs.planificar(self.raiz, UUID, "onyx", None)
        self.aplicar_fixture(anteriores, cambios)
        self.assertEqual(lfs.planificar(self.raiz, UUID, "onyx", None)[1], {})
        respaldo, = self.raiz.glob(".krn-010-respaldo-*")
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        passwd = next(entrada for entrada in manifiesto["archivos"] if entrada["ruta"] == "etc/passwd")
        self.assertEqual((respaldo / passwd["copia"]).read_bytes(), anteriores["etc/passwd"].datos)
        self.assertTrue(any(e["ruta"] == "etc/shadow" and e["copia"] is None for e in manifiesto["archivos"]))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(respaldo.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((respaldo / passwd["copia"]).stat().st_mode), 0o600)

    def test_fallo_tras_escrituras_revierte_archivos_y_hogar(self):
        inicial = self.estado()
        if os.name == "nt":
            with patch.object(lfs, "ejecutable_lfs", return_value=self.raiz / "bin/bash"):
                anteriores, cambios, hogar, _ = lfs.planificar(self.raiz, UUID, "onyx", "persona")
        else:
            anteriores, cambios, hogar, _ = lfs.planificar(self.raiz, UUID, "onyx", "persona")

        def fallo():
            self.assertTrue((self.raiz / "home/persona").is_dir())
            self.assertIn(b"persona:!:", (self.raiz / "etc/shadow").read_bytes())
            raise lfs.Bloqueo("Fallo simulado en la verificación final.")

        with self.assertRaisesRegex(lfs.Bloqueo, "archivos revertidos"):
            self.aplicar_fixture(anteriores, cambios, hogar, fallo)
        self.assertEqual(inicial, self.estado())
        self.assertFalse((self.raiz / "home/persona").exists())

    def test_sin_shadow_no_sustituye_credenciales_referenciadas(self):
        self.archivo("etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        bloqueos = []
        _, cambios, _, _ = lfs.planificar(self.raiz, UUID, "onyx", None, bloqueos)
        self.assertRegex(bloqueos[0], "shadow.*recuperación")
        self.assertNotIn("etc/shadow", cambios)
        self.assertIn("etc/fstab", cambios)

    def preparar_marcadores_lfs(self):
        self.archivo("etc/passwd", "root:x:0:0:root:/root:/bin/bash\n"
                     "bin:x:1:1:bin:/dev/null:/usr/bin/false\n"
                     "daemon:x:6:6:Daemon User:/dev/null:/usr/bin/false\n")
        self.archivo("etc/group", "root:x:0:\nbin:x:1:daemon\ndaemon:x:6:\n")

    def test_inicializa_solo_bases_protegidas_y_segunda_ejecucion_no_escribe(self):
        self.preparar_marcadores_lfs()
        inicial = self.estado()
        anteriores, cambios = lfs.planificar_autenticacion(self.raiz, conservar_publicas=True)
        self.assertEqual(set(cambios), {"etc/shadow", "etc/gshadow"})
        self.assertEqual(cambios["etc/shadow"].modo, 0o600)
        self.assertEqual(cambios["etc/gshadow"].modo, 0o600)
        self.assertIn(b"bin:!::daemon\n", cambios["etc/gshadow"].datos)
        for fila in cambios["etc/shadow"].datos.splitlines():
            self.assertEqual(fila.split(b":")[1], b"!")
        self.aplicar_fixture(anteriores, cambios, respaldar_todo=True)
        self.assertEqual(lfs.planificar_autenticacion(self.raiz)[1], {})
        self.assertEqual({ruta: self.estado()[ruta] for ruta in inicial}, inicial)
        respaldo, = self.raiz.glob(".krn-010-respaldo-*")
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        filas = {fila["ruta"]: fila for fila in manifiesto["archivos"]}
        self.assertEqual(set(filas), set(lfs.BASES_CUENTAS))
        self.assertFalse(filas["etc/passwd"]["modificado"])
        self.assertEqual((respaldo / filas["etc/passwd"]["copia"]).read_bytes(),
                         anteriores["etc/passwd"].datos)
        self.assertIsNone(filas["etc/shadow"]["copia"])

    def test_preservar_bases_publicas_bloquea_plan_que_requiere_editarlas(self):
        self.preparar_marcadores_lfs()
        for nombre in ("passwd", "group"):
            with self.subTest(nombre=nombre):
                ruta = self.raiz / "etc" / nombre
                anterior = ruta.read_bytes()
                ruta.write_bytes(anterior.replace(b"root:x:", b"root:!:", 1))
                with self.assertRaisesRegex(lfs.Bloqueo, "modificaría /etc/passwd o /etc/group"):
                    lfs.planificar_autenticacion(self.raiz, conservar_publicas=True)
                self.assertIn(f"etc/{nombre}", lfs.planificar_autenticacion(self.raiz)[1])
                ruta.write_bytes(anterior)
    def test_dry_run_de_autenticacion_solo_anuncia_bases_protegidas(self):
        self.preparar_marcadores_lfs()
        inicial = self.estado()
        argumentos = ["configurar", "--dry-run", "--initialize-auth", "--root", str(self.raiz),
                      "--device", str(self.raiz), "--uuid", UUID]
        with (patch.object(sys, "argv", argumentos), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(lfs, "identidad", return_value=(7, 11, 3)) as identidad,
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO()) as salida):
            self.assertEqual(lfs.main(), 0)
        self.assertEqual(identidad.call_args.args[-1], "ro")
        self.assertIn("Crear /etc/shadow.", salida.getvalue())
        self.assertIn("Crear /etc/gshadow.", salida.getvalue())
        self.assertNotIn("fstab", salida.getvalue())
        aplicar.assert_not_called()
        self.assertEqual(self.estado(), inicial)
        self.assertFalse(list(self.raiz.glob(".krn-010-*")))

    def test_inicializacion_revierte_las_bases_protegidas_si_falla_segunda_escritura(self):
        self.preparar_marcadores_lfs()
        inicial = self.estado()
        anteriores, cambios = lfs.planificar_autenticacion(self.raiz)
        escribir = lfs.escribir

        def fallar(ruta, archivo):
            if ruta.name == "gshadow":
                self.assertTrue((self.raiz / "etc/shadow").is_file())
                raise OSError("Fallo simulado al escribir gshadow.")
            escribir(ruta, archivo)

        with patch.object(lfs, "escribir", side_effect=fallar):
            with self.assertRaisesRegex(lfs.Bloqueo, "archivos revertidos"):
                self.aplicar_fixture(anteriores, cambios)
        self.assertEqual(self.estado(), inicial)
        self.assertEqual(lfs.planificar_autenticacion(self.raiz)[1], cambios)

    def test_inicializacion_bloquea_respaldo_o_estado_parcial(self):
        self.preparar_marcadores_lfs()
        self.archivo("etc/shadow-", "respaldo simulado\n", 0o600)
        with self.assertRaisesRegex(lfs.Bloqueo, "respaldo"):
            lfs.planificar_autenticacion(self.raiz)
        (self.raiz / "etc/shadow-").rename(self.raiz / "etc/shadow")
        with self.assertRaisesRegex(lfs.Bloqueo, "solo una"):
            lfs.planificar_autenticacion(self.raiz)

    def test_inicializacion_bloquea_credenciales_inesperadas(self):
        self.preparar_marcadores_lfs()
        self.archivo("etc/passwd", "root:valor_de_prueba:0:0:root:/root:/bin/bash\n"
                     "daemon:x:6:6::/:/usr/bin/false\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "Campo.*inesperado") as fallo:
            lfs.planificar_autenticacion(self.raiz)
        self.assertNotIn("valor_de_prueba", str(fallo.exception))

    def test_inicializacion_bloquea_pertenencias_incoherentes(self):
        self.preparar_marcadores_lfs()
        self.archivo("etc/group", "root:x:0:\nbin:x:1:ausente\ndaemon:x:6:\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "Miembros"):
            lfs.planificar_autenticacion(self.raiz)

    def test_gshadow_existente_incoherente(self):
        self.archivo("etc/gshadow", "otro:!::\n", 0o600)
        with self.assertRaisesRegex(lfs.Bloqueo, "huérfanas"):
            lfs.planificar(self.raiz, UUID, None, None)

    def test_rechaza_fstab_incompatible(self):
        self.archivo("etc/fstab", "UUID=otro / ext4 defaults 0 1\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "fstab"):
            lfs.planificar(self.raiz, UUID, "onyx", None)

    def test_system_config_es_idempotente_y_no_lee_cuentas_ni_locale(self):
        self.archivo("etc/passwd", "archivo fuera del alcance\n")
        self.archivo("etc/locale.conf", "LANG=otro.UTF-8\n")
        inicial = self.estado()
        with patch.object(lfs, "leer", wraps=lfs.leer) as leer:
            anteriores, cambios, hogar, _ = lfs.planificar(
                self.raiz, UUID, "onyx", None, solo_sistema=True)
        rutas = {"etc/fstab", "etc/hostname", "etc/hosts", "etc/nsswitch.conf"}
        self.assertEqual({llamada.args[1] for llamada in leer.call_args_list}, rutas)
        self.assertEqual(set(cambios), rutas)
        self.assertIsNone(hogar)
        self.assertEqual(cambios["etc/fstab"].datos.decode().split(),
                         [f"UUID={UUID}", "/", "ext4", "defaults", "0", "1"])
        self.aplicar_fixture(anteriores, cambios)
        self.assertEqual(lfs.planificar(self.raiz, UUID, "onyx", None, solo_sistema=True)[1], {})
        final = self.estado()
        for nombre in ("passwd", "group", "locale.conf"):
            ruta = str(Path("etc") / nombre)
            self.assertEqual(final[ruta], inicial[ruta])
        self.assertFalse((self.raiz / "etc/shadow").exists())
        respaldo, = self.raiz.glob(".krn-010-respaldo-*")
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        self.assertEqual({fila["ruta"] for fila in manifiesto["archivos"]}, rutas)

    def test_system_config_revierte_archivos_nuevos_y_hosts(self):
        inicial = self.estado()
        anteriores, cambios, _, _ = lfs.planificar(self.raiz, UUID, "onyx", None, solo_sistema=True)

        def fallo():
            self.assertIn(b"127.0.1.1\tonyx", (self.raiz / "etc/hosts").read_bytes())
            raise OSError("Fallo simulado después de escribir.")

        with self.assertRaisesRegex(lfs.Bloqueo, "archivos revertidos"):
            self.aplicar_fixture(anteriores, cambios, verificar_resultado=fallo)
        self.assertEqual(self.estado(), inicial)

    def test_system_config_rechaza_configuraciones_incompatibles(self):
        casos = (("fstab", "UUID=otro / ext4 defaults 0 1\n", "fstab"),
                 ("hostname", "distinto\n", "hostname"),
                 ("hosts", "127.0.0.1 localhost\n192.0.2.3 onyx\n", "Asociación"),
                 ("nsswitch.conf", "hosts: dns files\n", "política NSS"))
        for archivo, datos, mensaje in casos:
            with self.subTest(archivo=archivo):
                ruta = f"etc/{archivo}"
                anterior = (self.raiz / ruta).read_bytes() if (self.raiz / ruta).exists() else None
                self.archivo(ruta, datos)
                with self.assertRaisesRegex(lfs.Bloqueo, mensaje):
                    lfs.planificar(self.raiz, UUID, "onyx", None, solo_sistema=True)
                if anterior is None:
                    (self.raiz / ruta).unlink()
                else:
                    (self.raiz / ruta).write_bytes(anterior)

    def test_dry_run_system_config_valida_hostname_y_modulos_nss(self):
        inicial = self.estado()
        argv = ["configurar", "--dry-run", "--system-config", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID, "--hostname", "mal.nombre"]
        with (patch.object(sys, "argv", argv), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(lfs, "identidad", return_value=(7, 11, 3)) as identidad,
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO()) as salida):
            with self.assertRaisesRegex(lfs.Bloqueo, "Hostname simple inválido"):
                lfs.main()
            identidad.assert_not_called()
            argv[-1] = "onyx"
            self.assertEqual(lfs.main(), 2)
            self.assertIn("No se encontró el módulo NSS", salida.getvalue())
            (self.raiz / "usr/lib").mkdir(parents=True, exist_ok=True)
            for modulo in ("systemd", "mymachines", "resolve", "myhostname"):
                self.archivo(f"usr/lib/libnss_{modulo}.so.2", "módulo de prueba")
            self.assertEqual(lfs.main(), 0)
        self.assertEqual(identidad.call_args.args[-1], "ro")
        aplicar.assert_not_called()
        self.assertEqual(self.estado(), inicial)

    def test_exige_version_exacta(self):
        lfs.verificar_version(self.raiz)
        for version in ("13.0-systemd", "13.1", "13.1-systemd-rc2", ""):
            with self.subTest(version=version):
                self.archivo("etc/lfs-release", version)
                with self.assertRaisesRegex(lfs.Bloqueo, "13.1-systemd"):
                    lfs.verificar_version(self.raiz)

    def test_dry_run_y_diagnostico_sin_marcador(self):
        (self.raiz / "etc/lfs-release").unlink()
        original = self.estado()
        argumentos = ["configurar", "--dry-run", "--initialize-auth", "--root", str(self.raiz),
                      "--device", str(self.raiz), "--uuid", UUID]
        with (patch.object(sys, "argv", argumentos), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(lfs, "identidad", return_value=(7, 11, 3)),
              patch.object(lfs, "verificar_systemd"), patch.object(lfs.consola, "diagnosticar", return_value=[]),
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO()) as salida):
            self.assertEqual(lfs.main(), 0)
            self.assertIn("lfs-release ausente (opcional", salida.getvalue())
            self.assertIn("Evidencia insuficiente", salida.getvalue())
            argumentos[1:3] = ["--diagnose"]
            self.assertEqual(lfs.main(), 2)  # Las bases protegidas faltan en este fixture.
            aplicar.assert_not_called()
        self.assertEqual(self.estado(), original)

    def test_contradicciones_de_version_en_todas_las_rutas_de_aplicacion(self):
        self.archivo("etc/os-release", 'ID=lfs\nVERSION="13.0-systemd"\n')
        original = self.estado()
        argv = ["configurar", "--apply", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID]
        for alcance in (["--service-accounts"], ["--initialize-auth"],
                        ["--system-config", "--hostname", "onyx"],
                        ["--hostname", "onyx", "--user", "persona"]):
            with (self.subTest(alcance=alcance), patch.object(sys, "argv", argv + alcance),
                  patch.object(sys, "platform", "linux"),
                  patch.object(os, "geteuid", return_value=0, create=True),
                  patch.object(lfs, "identidad", return_value=(7, 11, 3)),
                  patch.object(lfs, "aplicar") as aplicar, patch("builtins.input") as confirmar,
                  redirect_stdout(io.StringIO())):
                with self.assertRaisesRegex(lfs.Bloqueo, "os-release.*distinta de 13.1-systemd"):
                    lfs.main()
                confirmar.assert_not_called()
                aplicar.assert_not_called()
        self.assertEqual(original, self.estado())

    def test_evidencia_alternativa_y_evidencia_insuficiente(self):
        (self.raiz / "etc/lfs-release").unlink()
        self.archivo("etc/os-release", "ID=lfs\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "Evidencia insuficiente"):
            lfs.verificar_version(self.raiz)
        self.archivo("etc/os-release", 'ID=lfs\nVERSION="13.1-systemd"\n')
        notas, conflictos = lfs.verificar_version(self.raiz)
        self.assertIn("13.1-systemd declarado por /etc/os-release.", notas)
        self.assertFalse(conflictos)
        self.archivo("etc/lsb-release", 'DISTRIB_ID="Linux From Scratch"\nDISTRIB_RELEASE="13.1"\n')
        with self.assertRaisesRegex(lfs.Bloqueo, "lsb-release.*distinta"):
            lfs.verificar_version(self.raiz)
        (self.raiz / "etc/os-release").unlink()
        self.archivo("etc/lsb-release", 'DISTRIB_ID="Linux From Scratch"\nDISTRIB_RELEASE="13.1-systemd"\n')
        self.assertIn("13.1-systemd declarado por /etc/lsb-release.", lfs.verificar_version(self.raiz)[0])

    @unittest.skipUnless(sys.platform == "linux", "Requiere semántica POSIX de ejecutables.")
    def test_aplicacion_rechaza_init_ajeno_y_evidencia_insuficiente(self):
        argv = ["configurar", "--apply", "--initialize-auth", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID]
        (self.raiz / "sbin/init").unlink()
        self.archivo("sbin/init", "otro init", 0o755)
        with (patch.object(sys, "argv", argv), patch.object(lfs, "identidad", return_value=(7, 11, 3)),
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO())):
            with self.assertRaisesRegex(lfs.Bloqueo, "init no apunta a systemd"):
                lfs.main()
            (self.raiz / "etc/lfs-release").unlink()
            with self.assertRaisesRegex(lfs.Bloqueo, "Evidencia insuficiente"):
                lfs.main()
            aplicar.assert_not_called()

    @unittest.skipUnless(sys.platform == "linux", "Requiere flock y procfs del anfitrión Linux.")
    def test_revalida_version_tras_confirmar(self):
        volumen = self.raiz.stat()
        argv = ["configurar", "--apply", "--initialize-auth", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID]

        def confirmar(prompt):
            if "UUID" in prompt:
                self.archivo("etc/os-release", 'ID=lfs\nVERSION="13.0-systemd"\n')
                return UUID
            return "INICIALIZAR SIN RECUPERAR CREDENCIALES"

        with (patch.object(sys, "argv", argv),
              patch.object(lfs, "identidad", return_value=(volumen.st_dev, volumen.st_ino, 3)),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch("builtins.input", side_effect=confirmar),
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO())):
            with self.assertRaisesRegex(lfs.Bloqueo, "os-release.*distinta"):
                lfs.main()
            aplicar.assert_not_called()
        self.assertFalse((self.raiz / "etc/shadow").exists())

    def test_consola_distingue_plantilla_enlace_dependencias_y_pam(self):
        for carpeta in ("usr/lib/systemd/system", "usr/lib/security", "usr/bin", "etc/pam.d", "run"):
            (self.raiz / carpeta).mkdir(parents=True, exist_ok=True)
        self.archivo("usr/lib/systemd/system/getty@.service",
                     "[Unit]\nAfter=systemd-user-sessions.service\nRequires=consola.service\n"
                     "[Service]\nExecStart=-/usr/bin/agetty -l /usr/bin/login %I\n")
        self.archivo("usr/lib/systemd/system/systemd-logind.service", "[Service]\n")
        self.archivo("usr/lib/security/pam_nologin.so", "fixture")
        self.archivo("etc/pam.d/login", "fixture")
        self.archivo("run/nologin", "mensaje privado")
        self.archivo("etc/login.defs", "NOLOGINS_FILE /etc/nologin\n")
        self.archivo("usr/bin/agetty", "fixture", 0o755)
        self.archivo("usr/bin/login", "fixture", 0o755)
        (self.raiz / "usr/lib/tmpfiles.d").mkdir()
        self.archivo("usr/lib/tmpfiles.d/systemd-nologin.conf", "fixture")

        def readelf(*orden):
            if orden[-1].endswith("login"):
                return "0x1 (NEEDED) Shared library: [libpam.so.0]\n"
            return "0x1 (NEEDED) Shared library: [libc.so.6]\n"

        with patch.object(lfs.consola, "ejecutable", side_effect=lambda ruta: ruta.is_file()):
            resultado = "\n".join(lfs.consola.diagnosticar(self.raiz, lfs.resolver_lfs, readelf))
        for esperado in ("getty@tty1.service: resuelve mediante plantilla",
                         "systemd-user-sessions.service: ausente", "systemd-logind.service: archivo disponible",
                         "Requires consola.service (sin archivo persistente verificable)",
                         "systemd-nologin.conf: presente", "/run/nologin: presente", "/etc/pam.d/login: presente",
                         "Módulos PAM: pam_nologin.so", "login enlaza con libpam",
                         "libpam.so.0 no encontrada", "agetty: ELF inspeccionado", "bash: ELF inspeccionado"):
            self.assertIn(esperado, resultado)
        self.assertNotIn("mensaje privado", resultado)

    def test_consola_shadow_sin_enlace_pam_y_cuentas_bloqueadas(self):
        self.archivo("etc/passwd", "root:x:0:0::/root:/bin/bash\npersona:x:1000:0::/home/persona:/bin/bash\n")
        self.archivo("etc/group", "root:x:0:\n")
        self.archivo("etc/shadow", "root:!marca_privada:::::::\npersona:*:::::::\n", 0o600)
        self.archivo("etc/gshadow", "root:!::\n", 0o600)
        (self.raiz / "root").mkdir()
        (self.raiz / "usr/bin").mkdir()
        self.archivo("bin/login", "fixture", 0o755)
        notas = "\n".join(lfs.auditar(self.raiz)[1])
        self.assertIn("root: contraseña bloqueada", notas)
        self.assertIn("persona: contraseña bloqueada", notas)
        self.assertNotIn("marca_privada", notas)
        with patch.object(lfs.consola, "ejecutable", side_effect=lambda ruta: ruta.is_file()):
            salida = "\n".join(lfs.consola.diagnosticar(
                self.raiz, lfs.resolver_lfs, lambda *orden: "0x1 (NEEDED) Shared library: [libcrypt.so.2]"))
        self.assertIn("login sin enlace directo a libpam", salida)
        self.assertIn("agetty: ejecutable ausente", salida)
        self.assertIn("Módulos PAM: ninguno", salida)

    def test_auditoria_detecta_duplicados_en_ambas_bases(self):
        self.archivo("etc/passwd", "root:!:0:0::/:/bin/bash\nroot:!:00:0::/:/bin/bash\n")
        self.archivo("etc/group", "root::0:\nroot::000:\n")
        _, _, errores = lfs.auditar(self.raiz)
        for esperado in ("UID duplicado 0", "GID duplicado 0", "passwd: nombre duplicado",
                         "group: nombre duplicado"):
            self.assertIn(esperado, "\n".join(errores))

    def test_onyx_y_referencias_invalidas_bloquean(self):
        self.archivo("etc/group", "root::0:\nusb::14:\ninput::16:\nkvm::17:\nrender::18:\n")
        self.archivo("etc/passwd", "root:!:0:0::/:/bin/bash\notro:!:18:99::/:/bin/bash\n")
        _, _, errores = lfs.auditar(self.raiz)
        for esperado in ("14: usb", "16: input", "kvm: ID existente 17", "18: render",
                         "UID 18: otro", "otro: GID primario"):
            self.assertIn(esperado, "\n".join(errores))

    def habilitar_fixture(self, unidad, base="/usr/lib/systemd/system"):
        enlaces = self.raiz / "usr/lib/systemd/system/multi-user.target.wants"
        enlaces.mkdir(parents=True, exist_ok=True)
        (enlaces / unidad).symlink_to(base + "/" + unidad)

    def unidad_fixture(self, nombre, contenido="[Unit]\n", base="etc/systemd/system"):
        (self.raiz / base / nombre).parent.mkdir(parents=True, exist_ok=True)
        self.archivo(f"{base}/{nombre}", contenido)

    def grafo_fixture(self):
        return lfs.auditoria.unidades_habilitadas(self.raiz, lfs.resolver_lfs, lfs.Bloqueo)

    def test_grafo_graphical_reproduce_clon_sin_display_manager_ni_slices(self):
        self.unidad_fixture("graphical.target",
                            "[Unit]\nRequires=multi-user.target\nWants=display-manager.service\n")
        default = self.raiz / "etc/systemd/system/default.target"
        default.symlink_to("graphical.target")
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=slices.target\n")
        self.unidad_fixture("slices.target", "[Unit]\nWants=-.slice system.slice\n")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertEqual(grafo.implicitas, {"-.slice", "system.slice"})
        self.assertIn(("graphical.target", "Requires", False), grafo.motivos["multi-user.target"])
        self.assertEqual(grafo.advertencias,
                         ["graphical.target: display-manager.service ausente; Wants= es opcional."])
        self.assertNotIn("display-manager.service", grafo.configuraciones)
        altas, notas, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(altas, ({}, {}))
        self.assertIn("Advertencia del grafo", "\n".join(notas))
        for nombre in grafo.implicitas:
            self.assertFalse((default.parent / nombre).exists())

    def test_grafo_wants_no_oculta_requires_o_bindsto_de_la_misma_unidad(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=ausente.service otro.target\n")
        self.unidad_fixture("otro.target", "[Unit]\nRequires=ausente.service\nBindsTo=segunda.service\n")
        grafo = self.grafo_fixture()
        self.assertTrue(any("Wants= es opcional" in nota for nota in grafo.advertencias))
        for relacion in ("ausente.service no se pudo resolver (Requires)",
                         "segunda.service no se pudo resolver (BindsTo)"):
            self.assertIn(relacion, "\n".join(grafo.indeterminadas))
        self.assertTrue(lfs.auditar(self.raiz)[2])

    def test_grafo_wants_con_configuracion_ilegible_es_indeterminado(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=ilegible.service\n")
        base = self.raiz / "etc/systemd/system"
        (base / "ilegible.service").write_bytes(b"\xff")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.advertencias)
        self.assertIn("ilegible.service", "\n".join(grafo.indeterminadas))

    def test_grafo_slices_implicitas_respetan_dropins_y_mascaras(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nRequires=-.slice system.slice\n")
        self.unidad_fixture("system.slice.d/20-dep.conf", "[Unit]\nRequires=prueba.target\n")
        self.unidad_fixture("prueba.target")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn(("system.slice", "Requires", False), grafo.motivos["prueba.target"])
        (self.raiz / "etc/systemd/system/-.slice").symlink_to("/dev/null")
        grafo = self.grafo_fixture()
        self.assertIn("-.slice", grafo.enmascaradas)
        self.assertNotIn("-.slice", grafo.implicitas)
        self.assertIn("-.slice enmascarada (Requires)", "\n".join(grafo.indeterminadas))

    def test_grafo_otras_perpetuas_y_unidad_de_dispositivo_indeterminada(self):
        self.unidad_fixture("multi-user.target",
                            "[Unit]\nRequires=init.scope -.mount\nWants=desconocido.device\n")
        grafo = self.grafo_fixture()
        self.assertEqual(grafo.implicitas, {"init.scope", "-.mount"})
        self.assertFalse(grafo.advertencias)
        self.assertIn("desconocido.device", "\n".join(grafo.indeterminadas))

    def test_grafo_wants_de_instancia_con_plantilla_aprovisiona_solo_la_estatica(self):
        self.unidad_fixture("multi-user.target",
                            "[Unit]\nWants=cuenta@uuidd.service display-manager.service\n")
        self.unidad_fixture("cuenta@.service", "[Service]\nUser=%i\n")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(altas[0]), {"uuidd"})
        self.assertEqual(altas[1], {"uuidd": 80})

    def test_grafo_default_alias_y_wants(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=directo.service\n")
        self.unidad_fixture("directo.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn(("default.target", "alias", False), grafo.motivos["multi-user.target"])
        self.assertIn(("multi-user.target", "Wants", False), grafo.motivos["directo.service"])

    def test_grafo_recorre_targets_transitivos(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nRequires=intermedio.target\n")
        self.unidad_fixture("intermedio.target", "[Unit]\nBindsTo=final.target\n")
        self.unidad_fixture("final.target", "[Unit]\nUpholds=servicio.service\n")
        self.unidad_fixture("servicio.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn(("final.target", "Upholds", False), grafo.motivos["servicio.service"])

    def test_grafo_excluye_enlaces_de_target_ajeno_y_wantedby(self):
        self.unidad_fixture("ajeno.target")
        self.unidad_fixture("externo.service", "[Install]\nWantedBy=multi-user.target\n")
        carpeta = self.raiz / "etc/systemd/system/ajeno.target.wants"
        carpeta.mkdir()
        (carpeta / "externo.service").symlink_to("../externo.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertNotIn("ajeno.target", grafo.configuraciones)
        self.assertNotIn("externo.service", grafo.configuraciones)

    def test_grafo_after_before_y_requisite_no_activan(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=orden.service\n")
        self.unidad_fixture("orden.service", "[Unit]\nAfter=solo.service\nBefore=solo.service\nRequisite=solo.service\n")
        self.unidad_fixture("solo.service")
        self.assertNotIn("solo.service", self.grafo_fixture().configuraciones)

    def test_grafo_lee_wants_y_requires_de_nombres_efectivos(self):
        for directorio, unidad in (("default.target.wants", "local.service"),
                                    ("multi-user.target.requires", "paquete.service")):
            base = "usr/lib/systemd/system"
            self.unidad_fixture(unidad, base=base)
            carpeta = self.raiz / base / directorio
            carpeta.mkdir()
            (carpeta / unidad).symlink_to("../" + unidad)
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn(".wants", {motivo[1] for motivo in grafo.motivos["local.service"]})
        self.assertIn(".requires", {motivo[1] for motivo in grafo.motivos["paquete.service"]})

    def test_grafo_alias_abs_y_override_del_destino(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=alias.service\n")
        self.unidad_fixture("real.service", "[Service]\nUser=messagebus\n", "usr/lib/systemd/system")
        self.unidad_fixture("real.service", "[Service]\nUser=uuidd\n")
        alias = self.raiz / "etc/systemd/system/alias.service"
        alias.symlink_to("/usr/lib/systemd/system/real.service")
        self.unidad_fixture("alias.service.d/20-extra.conf", "[Unit]\nWants=adicional.service\n")
        self.unidad_fixture("adicional.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertEqual(grafo.configuraciones["alias.service"]["User"], "uuidd")
        self.assertIn("adicional.service", grafo.configuraciones)
        self.assertEqual(set(lfs.auditar(self.raiz)[0][0]), {"uuidd"})

    def test_grafo_ciclos_y_aristas_multiples(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=ciclo.target comun.service\n")
        self.unidad_fixture("ciclo.target", "[Unit]\nRequires=default.target comun.service\n")
        self.unidad_fixture("comun.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertEqual(set(grafo.configuraciones),
                         {"default.target", "multi-user.target", "ciclo.target", "comun.service", "sysinit.target"})
        self.assertIn(("ciclo.target", "Requires", False), grafo.motivos["comun.service"])

    def test_grafo_dropin_mascara_por_precedencia_y_agrega_dependencia(self):
        self.unidad_fixture("multi-user.target.d/10-extra.conf", "[Unit]\nWants=vendor.service\n",
                            "usr/lib/systemd/system")
        self.unidad_fixture("multi-user.target.d/10-extra.conf", "[Unit]\nWants=local.service\n")
        self.unidad_fixture("multi-user.target.d/20-extra.conf", "[Unit]\nWants=\n")
        self.unidad_fixture("vendor.service")
        self.unidad_fixture("local.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn("local.service", grafo.configuraciones)
        self.assertNotIn("vendor.service", grafo.configuraciones)

    def test_grafo_mascaras_y_dependencias_rotas_o_ciclos_de_enlace(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=mascara.service rota.service bucle.service\n")
        carpeta = self.raiz / "etc/systemd/system"
        (carpeta / "mascara.service").symlink_to("/dev/null")
        (carpeta / "rota.service").symlink_to("/usr/lib/systemd/system/ausente.service")
        (carpeta / "bucle.service").symlink_to("bucle.service")
        grafo = self.grafo_fixture()
        self.assertIn("mascara.service", grafo.enmascaradas)
        self.assertNotIn("mascara.service", grafo.configuraciones)
        for nombre in ("rota.service", "bucle.service"):
            self.assertIn(nombre, "\n".join(grafo.indeterminadas))
        self.assertIn("Grafo indeterminado", "\n".join(lfs.auditar(self.raiz)[2]))

    def test_grafo_instancias_propagadas_y_dynamicuser(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=perfil@uuidd.target dinamico.service\n")
        self.unidad_fixture("perfil@.target")
        self.unidad_fixture("cuenta@.service", "[Service]\nUser=%i\n")
        self.unidad_fixture("dinamico.service", "[Service]\nUser=systemd-resolve\nDynamicUser=true\n")
        carpeta = self.raiz / "etc/systemd/system/perfil@.target.wants"
        carpeta.mkdir()
        (carpeta / "cuenta@.service").symlink_to("../cuenta@.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn("cuenta@uuidd.service", grafo.configuraciones)
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(altas[0]), {"uuidd"})

    def test_grafo_socket_timer_path_y_activacion_condicional(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=puerta.socket reloj.timer vigila.path\n")
        self.unidad_fixture("puerta.socket", "[Socket]\nService=servidor.service\n")
        self.unidad_fixture("reloj.timer", "[Timer]\nUnit=tarea.service\n")
        self.unidad_fixture("vigila.path", "[Path]\nUnit=tarea.service\n")
        self.unidad_fixture("servidor.service", "[Service]\nUser=uuidd\n")
        self.unidad_fixture("tarea.service", "[Service]\nUser=systemd-resolve\n")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertIn(("puerta.socket", "socket", True), grafo.motivos["servidor.service"])
        self.assertEqual(grafo.motivos["tarea.service"],
                         {("reloj.timer", "timer", True), ("vigila.path", "path", True)})
        self.assertEqual(set(lfs.auditar(self.raiz)[0][0]), {"uuidd", "systemd-resolve"})

    def test_grafo_socket_accept_usa_plantilla_y_confirma_usuario_fijo(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=puerta.socket\n")
        self.unidad_fixture("puerta.socket", "[Socket]\nAccept=yes\n")
        self.unidad_fixture("puerta@.service", "[Service]\nUser=uuidd\n")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(altas[0]), {"uuidd"})
        self.unidad_fixture("puerta@.service", "[Service]\nUser=%i\n")
        self.assertIn("indeterminado", "\n".join(lfs.auditar(self.raiz)[2]))
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=puerta@.service\n")
        self.assertIn("carece de instancia", "\n".join(self.grafo_fixture().indeterminadas))

    def test_grafo_cuentas_ajenas_sin_altas_y_colisiones_siguen_bloqueadas(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=alcanzable.service\n")
        self.unidad_fixture("alcanzable.service", "[Service]\nUser=uuidd\n")
        self.unidad_fixture("ajeno.service", "[Service]\nUser=systemd-oom\n")
        self.unidad_fixture("ajeno.target", "[Unit]\nWants=ajeno.service\n")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(altas[0]), {"uuidd"})
        self.archivo("etc/passwd", "root:!:0:0::/root:/bin/bash\najeno:!:80:0::/:/usr/bin/false\n")
        self.archivo("etc/group", "root::0:\najeno::80:\n")
        salida = "\n".join(lfs.auditar(self.raiz)[2])
        self.assertIn("UID 80: ajeno", salida)
        self.assertIn("GID 80: ajeno", salida)

    def test_grafo_resuelve_cadena_de_alias_y_override_intermedio(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nWants=alias.service\n")
        self.unidad_fixture("medio.service", "[Service]\nUser=messagebus\n", "usr/lib/systemd/system")
        self.unidad_fixture("real.service", "[Service]\nUser=uuidd\n")
        carpeta = self.raiz / "etc/systemd/system"
        (carpeta / "alias.service").symlink_to("/usr/lib/systemd/system/medio.service")
        (carpeta / "medio.service").symlink_to("real.service")
        grafo = self.grafo_fixture()
        self.assertFalse(grafo.indeterminadas)
        self.assertEqual(grafo.configuraciones["alias.service"]["User"], "uuidd")
        self.assertIn("real.service", grafo.configuraciones)

    def test_grafo_dependencia_predeterminada_y_mascara_obligatoria(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nRequires=arranque.service\n")
        self.unidad_fixture("arranque.service")
        self.unidad_fixture("sysinit.target", "[Unit]\nRequires=deshabilitada.service\n")
        (self.raiz / "etc/systemd/system/deshabilitada.service").symlink_to("/dev/null")
        grafo = self.grafo_fixture()
        self.assertIn(("arranque.service", "dependencia predeterminada", False),
                      grafo.motivos["sysinit.target"])
        self.assertIn("deshabilitada.service enmascarada", "\n".join(grafo.indeterminadas))

    def test_grafo_enlace_con_destino_incongruente_es_indeterminado(self):
        self.unidad_fixture("bueno.service")
        self.unidad_fixture("otro.service")
        carpeta = self.raiz / "etc/systemd/system/multi-user.target.wants"
        carpeta.mkdir()
        (carpeta / "bueno.service").symlink_to("../otro.service")
        grafo = self.grafo_fixture()
        self.assertIn("bueno.service", "\n".join(grafo.indeterminadas))
        self.assertNotIn("bueno.service", grafo.configuraciones)

    @unittest.skipUnless(sys.platform == "linux", "Requiere plataforma Linux.")
    def test_cli_grafo_indeterminado_bloquea_antes_de_confirmar(self):
        self.unidad_fixture("multi-user.target", "[Unit]\nRequires=ausente.service\n")
        argv = ["configurar", "--apply", "--service-accounts", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID]
        inicial = self.estado_archivos_cuentas()
        with (patch.object(sys, "argv", argv), patch.object(lfs, "identidad"),
              patch("builtins.input") as confirmar, patch.object(lfs, "aplicar") as aplicar,
              redirect_stdout(io.StringIO()) as salida):
            self.assertEqual(lfs.main(), 2)
        confirmar.assert_not_called()
        aplicar.assert_not_called()
        self.assertIn("Grafo indeterminado", salida.getvalue())
        self.assertEqual(self.estado_archivos_cuentas(), inicial)

    def estado_archivos_cuentas(self):
        return {nombre: (self.raiz / nombre).read_bytes()
                for nombre in lfs.BASES_CUENTAS if (self.raiz / nombre).is_file()}

    def servicio_uuidd(self, directivas="User=uuidd"):
        (self.raiz / "usr/lib/systemd/system").mkdir()
        self.archivo("usr/lib/systemd/system/uuidd.service",
                     f"[Service]\n{directivas}\n")
        self.habilitar_fixture("uuidd.service")
        (self.raiz / "usr/bin").mkdir()
        self.archivo("usr/bin/false", "ejecutable simulado", 0o755)

    def bases_uuidd(self, gid_primario=80, gid_grupo=80, uid=80):
        self.archivo("etc/passwd",
                     f"root:x:0:0::/root:/bin/bash\nuuidd:x:{uid}:{gid_primario}::/:/usr/bin/false\n")
        grupo = "" if gid_grupo is None else f"uuidd:x:{gid_grupo}:\n"
        self.archivo("etc/group", "root:x:0:\nlocal:x:1000:\n" + grupo)
        self.archivo("etc/shadow", "root:!:::::::\nuuidd:!:::::::\n", 0o600)
        grupo_protegido = "" if gid_grupo is None else "uuidd:!::\n"
        self.archivo("etc/gshadow", "root:!::\nlocal:!::\n" + grupo_protegido, 0o600)

    def test_cuenta_servicio_bloquea_gid_primario_distinto(self):
        self.servicio_uuidd()
        self.bases_uuidd(gid_primario=1000)
        inicial = self.estado()
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertIn("uuidd: GID primario existente 1000, LFS requiere 80", "\n".join(errores))
        self.assertEqual(altas, ({}, {}))
        self.assertEqual(self.estado(), inicial)

    def test_cuenta_servicio_bloquea_grupo_privado_ausente(self):
        self.servicio_uuidd()
        self.bases_uuidd(gid_primario=1000, gid_grupo=None)
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertIn("uuidd: falta su grupo privado uuidd (GID esperado 80)", "\n".join(errores))
        self.assertEqual(altas, ({}, {}))

    def test_cuenta_servicio_bloquea_gid_del_grupo_privado_distinto(self):
        self.servicio_uuidd()
        self.bases_uuidd(gid_primario=2000, gid_grupo=2000)
        _, _, errores = lfs.auditar(self.raiz)
        self.assertIn("uuidd: grupo privado uuidd con GID 2000, LFS requiere 80", "\n".join(errores))

    def test_cuenta_servicio_bloquea_uid_distinto(self):
        self.servicio_uuidd()
        self.bases_uuidd(uid=2000)
        _, _, errores = lfs.auditar(self.raiz)
        self.assertIn("uuidd.service: uuidd: UID existente 2000, LFS requiere 80", "\n".join(errores))

    def test_cuenta_y_grupo_correctos_al_resolver_uid_numerico(self):
        self.servicio_uuidd("User=80")
        self.bases_uuidd()
        inicial = self.estado()
        for _ in range(2):
            altas, _, errores = lfs.auditar(self.raiz)
            self.assertFalse(errores)
            self.assertEqual(altas, ({}, {}))
            self.assertFalse(lfs.planificar_cuentas(self.raiz, altas)[1])
        self.assertEqual(self.estado(), inicial)

    def test_dynamicuser_revisa_cuenta_estatica_reutilizada(self):
        self.servicio_uuidd("DynamicUser=yes")
        self.bases_uuidd(gid_primario=1000)
        _, _, errores = lfs.auditar(self.raiz)
        self.assertIn("uuidd: GID primario existente 1000", "\n".join(errores))

    def test_cuenta_servicio_exige_registro_en_base_protegida(self):
        self.servicio_uuidd()
        self.bases_uuidd()
        self.archivo("etc/gshadow", "root:!::\nlocal:!::\n", 0o600)
        _, _, errores = lfs.auditar(self.raiz)
        self.assertIn("/etc/gshadow", "\n".join(errores))

    def test_altas_no_inicializan_bases_protegidas_ni_reescriben_registros(self):
        self.servicio_uuidd()
        inicial = self.estado()
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertIn("uuidd", altas[0])
        with self.assertRaisesRegex(lfs.Bloqueo, "requiere shadow y gshadow"):
            lfs.planificar_cuentas(self.raiz, altas)
        self.assertEqual(self.estado(), inicial)

    def test_cuenta_nueva_reutiliza_grupo_correcto_sin_modificarlo(self):
        self.servicio_uuidd()
        self.bases_uuidd()
        self.archivo("etc/passwd", "root:x:0:0::/root:/bin/bash\n")
        self.archivo("etc/shadow", "root:!:::::::\n", 0o600)
        inicial = self.estado()
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(altas[1], {})
        anteriores, cambios = lfs.planificar_cuentas(self.raiz, altas)
        self.assertEqual(set(cambios), {"etc/passwd", "etc/shadow"})
        self.aplicar_fixture(anteriores, cambios)
        final = self.estado()
        self.assertEqual(final["etc/group"], inicial["etc/group"])
        self.assertEqual(final["etc/gshadow"], inicial["etc/gshadow"])
        self.assertEqual(final["etc/passwd"][0], inicial["etc/passwd"][0]
                         + b"uuidd:x:80:80::/dev/null:/usr/bin/false\n")
        self.assertEqual(final["etc/shadow"][0], inicial["etc/shadow"][0]
                         + b"uuidd:!:::::::\n")

    def test_audita_x_en_ambas_bases_y_rechaza_reparacion_insegura(self):
        self.servicio_uuidd()
        self.bases_uuidd()
        self.archivo("etc/shadow", "root:!:::::::\nuuidd:x:::::::\n", 0o600)
        self.archivo("etc/gshadow", "root:!::\nlocal:!::\nuuidd:x::\n", 0o600)
        inicial = self.estado()
        _, _, errores = lfs.auditar(self.raiz)
        for nombre in ("shadow", "gshadow"):
            self.assertIn(f"/etc/{nombre}: uuidd: marcador x", "\n".join(errores))
        with self.assertRaisesRegex(lfs.Bloqueo, "marcador x"):
            lfs.planificar_autenticacion(self.raiz)
        self.assertEqual(self.estado(), inicial)
        if os.name == "posix":
            (self.raiz / "etc/shadow").chmod(0o400)
            _, _, errores = lfs.auditar(self.raiz)
            for mensaje in ("modo 0400", "/etc/shadow: uuidd: marcador x",
                            "/etc/gshadow: uuidd: marcador x"):
                self.assertIn(mensaje, "\n".join(errores))

    def test_conserva_credenciales_sinteticas_y_cuentas_bloqueadas(self):
        self.servicio_uuidd()
        self.bases_uuidd()
        # Marcador sintetico de formato, sin credencial de una instalacion.
        campo = "$" + "6" + "$" + "sal" + "$" + ("A" * 86)
        self.archivo("etc/shadow", f"root:{campo}:::::::\nuuidd:!!:::::::\n", 0o600)
        self.archivo("etc/gshadow", f"root:!::\nlocal:{campo}::\nuuidd:!{campo}::\n", 0o600)
        inicial = self.estado()
        for _ in range(2):
            altas, _, errores = lfs.auditar(self.raiz)
            self.assertFalse(errores)
            self.assertFalse(lfs.planificar_cuentas(self.raiz, altas)[1])
        self.assertEqual(self.estado(), inicial)
        for inseguro in ("x", "!x", "$abc", ""):
            self.assertNotIn(lfs.estado_credencial(inseguro, False),
                             {"credencial existente", "bloqueada"})

    @unittest.skipUnless(os.name == "posix", "Requiere modos y propietarios POSIX.")
    def test_audita_0400_y_propietario_incorrecto_sin_cambiarlos(self):
        self.bases_uuidd()
        shadow = self.raiz / "etc/shadow"
        shadow.chmod(0o400)
        group = self.raiz / "etc/group"
        os.chown(group, 0, 1000)
        _, _, errores = lfs.auditar(self.raiz)
        self.assertIn("modo 0400", "\n".join(errores))
        self.assertIn("UID:GID 0:1000", "\n".join(errores))
        with self.assertRaises(lfs.Bloqueo):
            lfs.planificar_autenticacion(self.raiz)
        self.assertEqual(stat.S_IMODE(shadow.stat().st_mode), 0o400)
        self.assertEqual(group.stat().st_gid, 1000)
        shadow.chmod(0o600)
        os.chown(group, 0, 0)
        self.assertFalse(lfs.auditar(self.raiz)[2])
        self.assertFalse(lfs.planificar_autenticacion(self.raiz)[1])

    def test_solo_planea_altas_con_activacion_confirmada(self):
        self.servicio_uuidd()
        enlace = self.raiz / "usr/lib/systemd/system/multi-user.target.wants/uuidd.service"
        enlace.unlink()
        altas, notas, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(altas, ({}, {}))
        self.assertIn("activacion no confirmada", "\n".join(notas))
        self.habilitar_fixture("uuidd.service")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(altas[0]), {"uuidd"})
        self.assertEqual(altas[1], {"uuidd": 80})

    def test_altas_de_referencia_para_servicios_y_grupos_habilitados(self):
        base = "usr/lib/systemd/system"
        (self.raiz / base).mkdir()
        cuentas = {
            "messagebus": 18, "systemd-network": 76, "systemd-oom": 81,
            "systemd-resolve": 77, "systemd-timesync": 78,
        }
        for nombre in cuentas:
            unidad = nombre + ".service"
            self.archivo(f"{base}/{unidad}", f"[Service]\nUser={nombre}\n")
            self.habilitar_fixture(unidad)
        self.archivo(f"{base}/systemd-journald.service", "[Service]\n")
        self.habilitar_fixture("systemd-journald.service")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual({nombre: ficha[0] for nombre, ficha in altas[0].items()}, cuentas)
        self.assertEqual(altas[1], cuentas | {"systemd-journal": 23})

    def test_gid_reservados_y_referencias_udev_systemd(self):
        self.archivo("etc/group", "root::0:\nusb::14:\ninput::16:\nrender::18:\nkvm::17:\n")
        (self.raiz / "etc/udev/rules.d").mkdir(parents=True)
        self.archivo("etc/udev/rules.d/80-fixture.rules", 'SUBSYSTEM=="usb", GROUP="usb"\n')
        (self.raiz / "etc/systemd/system").mkdir(parents=True)
        self.archivo("etc/systemd/system/fixture.service", "[Service]\nSupplementaryGroups=input 18\n")
        _, notas, errores = lfs.auditar(self.raiz, inventario_gid=True)
        for mensaje in ("14: usb", "16: input", "18: render", "kvm: ID existente 17"):
            self.assertIn(mensaje, "\n".join(errores))
        for mensaje in ("GID 14: referencia udev", "GID 16: referencia systemd",
                        "GID 18: referencia systemd", "GID 61: correccion pendiente"):
            self.assertIn(mensaje, "\n".join(notas))

    @unittest.skipUnless(sys.platform == "linux", "Requiere atributos POSIX de Linux.")
    def test_inventario_detecta_propiedad_numerica_y_acl(self):
        self.archivo("etc/group", "root::0:\nusb::14:\n")
        self.archivo("etc/fixture", "contenido simulado")
        ruta = self.raiz / "etc/fixture"
        os.chown(ruta, 0, 14)
        struct = lfs.auditoria.struct
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", clase, permisos, gid)
            for clase, permisos, gid in ((1, 6, 0xffffffff), (4, 4, 0xffffffff),
                                         (8, 4, 14), (16, 4, 0xffffffff), (32, 0, 0xffffffff))
        )
        os.setxattr(ruta, "system.posix_acl_access", acl)
        _, notas, errores = lfs.auditar(self.raiz, inventario_gid=True)
        self.assertTrue(errores)
        self.assertIn("GID 14: propietario de grupo numerico en /etc/fixture.", notas)
        self.assertIn("GID 14: ACL POSIX de grupo en /etc/fixture.", notas)

    def test_evidencia_de_construccion_y_componente_no_sustituye_version(self):
        for carpeta in ("var/log", "usr/lib/pkgconfig"):
            (self.raiz / carpeta).mkdir(parents=True)
        self.archivo("usr/lib/pkgconfig/systemd.pc", "Version: 261.2\n")
        self.archivo("var/log/lfs-build.log", "LFS_VERSION=13.1-systemd\n")
        (self.raiz / "etc/lfs-release").unlink()
        notas, errores = lfs.verificar_version(self.raiz, aplicar=False)
        self.assertFalse(errores)
        self.assertIn("version indeterminada", "\n".join(notas))
        self.assertIn("261.2", "\n".join(notas))
        with self.assertRaises(lfs.Bloqueo):
            lfs.verificar_version(self.raiz)
        self.archivo("etc/os-release", "ID=lfs\nVERSION_ID=13.1-systemd\n")
        lfs.verificar_version(self.raiz)
        self.archivo("var/log/lfs-build.log", "LFS_VERSION=12.4-systemd\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "construccion incompatible"):
            lfs.verificar_version(self.raiz)

    def test_solo_altas_requeridas_y_conserva_credenciales_y_configs(self):
        self.archivo("etc/passwd", "root:x:0:0:root:/root:/bin/bash\nkiara:x:1000:1000::/home/kiara:/bin/bash\n")
        self.archivo("etc/group", "root:x:0:\nlocal:x:1000:kiara\n")
        self.archivo("etc/shadow", "root:!:::::::\nkiara:!::::100:::\n", 0o600)
        self.archivo("etc/gshadow", "root:!::\nlocal:!:kiara:kiara\n", 0o600)
        servicios = self.raiz / "usr/lib/systemd/system"
        servicios.mkdir(parents=True)
        self.archivo("usr/lib/systemd/system/ejemplo.service",
                     "[Service]\nUser=systemd-network\nSupplementaryGroups=systemd-journal\n")
        self.archivo("usr/lib/systemd/system/dinamico.service",
                     "[Service]\nDynamicUser=yes\nUser=systemd-resolve\n")
        self.habilitar_fixture("ejemplo.service")
        self.habilitar_fixture("dinamico.service")
        ajustes = self.raiz / "etc/systemd/system/ejemplo.service.d"
        ajustes.mkdir(parents=True)
        self.archivo("etc/systemd/system/ejemplo.service.d/override.conf",
                     "[Service]\nUser=uuidd\nSupplementaryGroups=\n")
        (self.raiz / "usr/bin").mkdir()
        self.archivo("usr/bin/false", "ejecutable simulado", 0o755)
        alta, notas, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(set(alta[0]), {"uuidd"})
        self.assertEqual(set(alta[1]), {"uuidd"})
        self.assertIn("dinamico.service: DynamicUser activo.", notas)
        anteriores, cambios = lfs.planificar_cuentas(self.raiz, alta)
        self.assertEqual(set(cambios), set(lfs.BASES_CUENTAS))
        self.aplicar_fixture(anteriores, cambios)
        for nombre, anterior in anteriores.items():
            archivo = self.raiz / nombre
            self.assertTrue(archivo.read_bytes().startswith(anterior.datos))
            if os.name == "posix":
                self.assertEqual((archivo.stat().st_uid, archivo.stat().st_gid), (0, 0))
                self.assertEqual(stat.S_IMODE(archivo.stat().st_mode),
                                 0o600 if nombre in lfs.BASES_CUENTAS[2:] else 0o644)
        self.assertEqual((self.raiz / "etc/locale.conf").read_bytes(), b"LANG=es_HN.UTF-8\n")
        alta, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertFalse(lfs.planificar_cuentas(self.raiz, alta)[1])

    @unittest.skipUnless(sys.platform == "linux", "Requiere flock y procfs del anfitrión Linux.")
    def test_cli_cuentas_simula_bloquea_y_aplica(self):
        servicios = self.raiz / "usr/lib/systemd/system"
        servicios.mkdir(parents=True)
        self.archivo("usr/lib/systemd/system/uuidd.service", "[Service]\nUser=uuidd\n")
        self.habilitar_fixture("uuidd.service")
        (self.raiz / "usr/bin").mkdir()
        self.archivo("usr/bin/false", "ejecutable simulado", 0o755)
        self.archivo("etc/group", "root::0:\nusb::14:\n")
        argv = ["configurar", "--apply", "--service-accounts", "--root", str(self.raiz),
                "--device", str(self.raiz), "--uuid", UUID]
        volumen = self.raiz.stat()
        with (patch.object(sys, "argv", argv),
              patch.object(lfs, "identidad", return_value=(volumen.st_dev, volumen.st_ino, 3)),
              patch.object(lfs, "verificar_systemd"),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch("builtins.input", side_effect=[UUID, "REVISÉ IDENTIDADES Y REFERENCIAS"]) as confirmar,
              redirect_stdout(io.StringIO()) as salida):
            self.assertEqual(lfs.main(), 2)
            confirmar.assert_not_called()
            self.assertIn("usb ocupa el ID reservado", salida.getvalue())
            self.assertFalse(list(self.raiz.glob(".krn-010-*")))
            self.archivo("etc/passwd", "root:x:0:0::/root:/bin/bash\n")
            self.archivo("etc/group", "root:x:0:\n")
            self.archivo("etc/shadow", "root:!:::::::\n", 0o600)
            self.archivo("etc/gshadow", "root:!::\n", 0o600)
            (self.raiz / "etc/lfs-release").unlink()
            self.archivo("etc/os-release", 'ID=lfs\nVERSION="13.1-systemd"\n')
            inicial = self.estado()
            argv[1] = "--dry-run"
            self.assertEqual(lfs.main(), 0)
            self.assertEqual(self.estado(), inicial)
            confirmar.assert_not_called()
            argv[1] = "--apply"
            self.assertEqual(lfs.main(), 0)
            self.assertIn(b"uuidd:x:80:80:", (self.raiz / "etc/passwd").read_bytes())
            self.assertIn(b"uuidd:!:::::::", (self.raiz / "etc/shadow").read_bytes())
            self.assertEqual(len(list(self.raiz.glob(".krn-010-respaldo-*"))), 1)
            self.assertEqual(confirmar.call_count, 2)
            self.assertEqual(lfs.main(), 0)
            self.assertEqual(confirmar.call_count, 2)
            self.bases_uuidd(gid_primario=1000)
            incompatible = self.estado()
            for modo in ("--diagnose", "--dry-run", "--apply"):
                argv[1] = modo
                self.assertEqual(lfs.main(), 2)
                self.assertEqual(self.estado(), incompatible)
            self.assertEqual(confirmar.call_count, 2)
            self.assertEqual(salida.getvalue().count("GID primario existente 1000"), 3)

    def test_detecta_usuario_del_daemon_dbus_instalado(self):
        for carpeta in ("usr/lib/systemd/system", "usr/bin", "usr/share/dbus-1"):
            (self.raiz / carpeta).mkdir(parents=True)
        self.archivo("usr/bin/dbus-daemon", "ejecutable simulado", 0o755)
        self.archivo("usr/share/dbus-1/system.conf", "<busconfig><user>messagebus</user></busconfig>")
        self.archivo("usr/lib/systemd/system/dbus.service",
                     "[Service]\nExecStart=/usr/bin/dbus-daemon --system\n")
        self.habilitar_fixture("dbus.service")
        altas, _, errores = lfs.auditar(self.raiz)
        self.assertFalse(errores)
        self.assertEqual(altas[0]["messagebus"], [18, "messagebus", "/run/dbus"])
        self.assertEqual(altas[1], {"messagebus": 18})

    def test_rechaza_requisito_desconocido_y_discierne_socket(self):
        (self.raiz / "etc/systemd/system").mkdir(parents=True)
        self.archivo("etc/systemd/system/ejemplo.socket",
                     "[Socket]\nSocketUser=desconocido\nSocketGroup=clock\n")
        self.habilitar_fixture("ejemplo.socket", "/etc/systemd/system")
        alta, _, errores = lfs.auditar(self.raiz)
        self.assertEqual(alta[1], {"clock": 14})
        self.assertTrue(any("desconocido ausente" in e for e in errores))

    def test_bloquea_enlace_en_ruta_administrada(self):
        ruta = self.raiz / "etc/fstab"
        try:
            ruta.symlink_to(self.raiz / "etc/hosts")
        except OSError as error:
            self.skipTest(f"No se pueden crear enlaces simbólicos: {error}")
        with self.assertRaisesRegex(lfs.Bloqueo, "enlaces"):
            lfs.planificar(self.raiz, UUID, "onyx", None)

    def test_bloquea_enlace_duro_en_ruta_administrada(self):
        os.link(self.raiz / "etc/hosts", self.raiz / "etc/fstab")
        with self.assertRaisesRegex(lfs.Bloqueo, "enlaces"):
            lfs.planificar(self.raiz, UUID, "onyx", None)

    def test_apply_rechaza_confirmacion_parcial_sin_escribir(self):
        inicial = self.estado()
        argumentos = ["configurar", "--apply", "--root", str(self.raiz), "--device", str(self.raiz),
                      "--uuid", UUID, "--hostname", "onyx", "--user", "persona"]
        for modulo in ("systemd", "mymachines", "resolve", "myhostname"):
            (self.raiz / "usr/lib").mkdir(parents=True, exist_ok=True)
            self.archivo(f"usr/lib/libnss_{modulo}.so.2", "módulo de prueba")
        with (patch.object(sys, "argv", argumentos), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(lfs, "identidad", return_value=(7, 11, 3)) as identidad,
              patch.object(lfs, "verificar_systemd"), patch.object(lfs, "verificar_locale"),
              patch.object(lfs, "verificar_init"),
              patch.object(lfs, "ejecutable_lfs"),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch("builtins.input", return_value=UUID[:8]),
              patch.object(lfs, "aplicar") as aplicar, redirect_stdout(io.StringIO())):
            with self.assertRaisesRegex(lfs.Bloqueo, "Confirmación incorrecta"):
                lfs.main()
        self.assertEqual(identidad.call_args.args[-1], "rw")
        aplicar.assert_not_called()
        self.assertEqual(inicial, self.estado())

    def test_locale_requiere_entrada_en_archivo_de_lfs(self):
        carpeta = self.raiz / "usr/lib/locale"
        carpeta.mkdir(parents=True)
        self.archivo("usr/lib/locale/locale-archive", "archivo de prueba")
        with patch.object(lfs, "consultar", return_value="en_US.utf8\nes_HN.utf8\n") as consulta:
            lfs.verificar_locale(self.raiz)
        consulta.assert_called_once_with("localedef", "--list-archive", str(carpeta / "locale-archive"))
        with patch.object(lfs, "consultar", return_value="en_US.utf8\n"):
            with self.assertRaisesRegex(lfs.Bloqueo, "no figura"):
                lfs.verificar_locale(self.raiz)

    @unittest.skipUnless(os.name == "posix", "Requiere permisos POSIX y chown.")
    def test_cuenta_con_hogar_es_idempotente_y_permanece_bloqueada(self):
        anteriores, cambios, hogar, _ = lfs.planificar(self.raiz, UUID, "onyx", "persona")
        self.aplicar_fixture(anteriores, cambios, hogar)
        self.assertEqual(lfs.planificar(self.raiz, UUID, "onyx", "persona")[1:3], ({}, None))
        self.assertEqual((self.raiz / "home/persona").stat().st_uid, hogar[1])
        self.assertIn(b"persona:!:", (self.raiz / "etc/shadow").read_bytes())


if __name__ == "__main__":
    unittest.main()
