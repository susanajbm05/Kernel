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


UUID = "35aff4c3-b09a-4f70-ba0c-ee1608655e6d"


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

    def test_uuid_del_lanzador_llega_intacto_a_la_validacion_del_volumen(self):
        lanzador = Path(__file__).with_name("ejecutar-dry-run.sh").read_bytes()
        argumento = lanzador.split(b"--uuid ", 1)[1].split(b"\n", 1)[0].decode("ascii")
        self.assertEqual(argumento, UUID)
        base = Path(Path.cwd().anchor)
        raiz, dispositivo = base / "mnt/onyx", base / "dev/sda1"
        argv = ["configurar", "--dry-run", "--root", str(raiz),
                "--device", str(dispositivo), "--uuid", argumento]
        with (patch.object(sys, "argv", argv), patch.object(sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=0, create=True),
              patch.object(Path, "resolve", lambda ruta, strict: ruta),
              patch.object(lfs, "identidad", side_effect=lfs.Bloqueo("Volumen simulado")) as identidad):
            with self.assertRaisesRegex(lfs.Bloqueo, "Volumen simulado"):
                lfs.main()
            identidad.assert_called_once_with(raiz, dispositivo, UUID, "ro")
            argv[-1] = UUID + "\r"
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
            "fstype": "ext4", "maj:min": "8:1", "vfs-options": "ro,relatime", "id": 12}]})
        superblock = f"UUID={UUID}\nTYPE=ext4\n"
        inventario = f"8:1 {UUID}\n"
        with (patch.object(Path, "stat", lambda ruta: metadatos[ruta]),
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
        for carpeta in ("etc", "home", "bin"):
            (self.raiz / carpeta).mkdir()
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
            (self.raiz / "usr/lib").mkdir(parents=True)
            for modulo in ("systemd", "mymachines", "resolve", "myhostname"):
                self.archivo(f"usr/lib/libnss_{modulo}.so.2", "módulo de prueba")
            self.assertEqual(lfs.main(), 0)
        self.assertEqual(identidad.call_args.args[-1], "ro")
        aplicar.assert_not_called()
        self.assertEqual(self.estado(), inicial)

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
