"""Tests de migracion con bases sinteticas y sin discos montados."""
import contextlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

import migrar_gid as gid
from migrar_gid import lfs


@unittest.skipUnless(sys.platform == "linux" and os.geteuid() == 0, "Requiere Linux y root.")
class Migracion(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.archivo("etc/passwd", "root:x:0:0::/root:/bin/bash\npersona:x:1000:1000::/:/bin/bash\n")
        self.archivo("etc/group", "root:x:0:\nusb:x:14:persona\ninput:x:16:\nkvm:x:17:\nrender:x:18:\nlocal:x:1000:\n")
        self.archivo("etc/shadow", "root:!:::::::\npersona:!:::::::\n", 0o600)
        self.archivo("etc/gshadow", "root:!::\nusb:!:persona:persona\ninput:!::\nkvm:!::\nrender:!::\nlocal:!::\n", 0o600)

    def archivo(self, ruta, datos, modo=0o644):
        path = self.raiz / ruta
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(datos)
        path.chmod(modo)
        return path

    def aplicar(self, validar=lambda: None):
        bases, cambios = gid.planificar(self.raiz)
        with contextlib.redirect_stdout(io.StringIO()):
            lfs.aplicar(self.raiz, bases, cambios, None, "fixture", lambda: None, validar,
                        respaldar_todo=True, preservar_metadatos_respaldo=True)
        return bases, cambios

    def test_migracion_preserva_bases_registros_y_respaldo_y_es_idempotente(self):
        gid.inventario(self.raiz)
        bases, cambios = self.aplicar()
        self.assertEqual(set(cambios), {"etc/group"})
        self.assertEqual(gid.leer_bases(self.raiz), bases | cambios)
        self.assertEqual(gid.planificar(self.raiz)[1], {})
        grupo = cambios["etc/group"].datos
        for marca in (b"usb:x:100:persona", b"input:x:24:", b"kvm:x:61:", b"render:x:101:", b"local:x:1000:"):
            self.assertIn(marca, grupo)
        respaldo, = self.raiz.glob(".krn-010-respaldo-*")
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        for fila in manifiesto["archivos"]:
            atributo = bases[fila["ruta"]]
            copia = respaldo / fila["copia"]
            estado = copia.stat()
            self.assertEqual((copia.read_bytes(), estado.st_mode & 0o777, estado.st_uid, estado.st_gid),
                             (atributo.datos, atributo.modo, atributo.uid, atributo.gid))

    def test_revierte_fallo_de_verificacion(self):
        inicial = gid.leer_bases(self.raiz)
        def fallo():
            raise RuntimeError("fixture")
        with self.assertRaisesRegex(lfs.Bloqueo, "archivos revertidos"):
            self.aplicar(fallo)
        self.assertEqual(gid.leer_bases(self.raiz), inicial)

    def test_gid_primario_o_destino_ocupado_bloquean(self):
        passwd = self.raiz / "etc/passwd"
        original = passwd.read_text()
        passwd.write_text(original.replace("1000:1000", "1000:14"))
        with self.assertRaisesRegex(lfs.Bloqueo, "GID primario"):
            gid.planificar(self.raiz)
        passwd.write_text(original)
        group = self.raiz / "etc/group"
        group.write_text(group.read_text() + "otro:x:100:\n")
        gshadow = self.raiz / "etc/gshadow"
        gshadow.write_text(gshadow.read_text() + "otro:!::\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "GID 100 ocupado"):
            gid.planificar(self.raiz)

    def test_propietario_y_acl_bloquean(self):
        ruta = self.archivo("datos", "fixture")
        os.chown(ruta, 0, 101)
        with self.assertRaisesRegex(lfs.Bloqueo, "GID propietario"):
            gid.inventario(self.raiz)
        os.chown(ruta, 0, 0)
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", a, p, n) for a, p, n in
            ((1, 6, 0xffffffff), (4, 4, 0xffffffff), (8, 4, 100), (16, 4, 0xffffffff), (32, 0, 0xffffffff)))
        os.setxattr(ruta, "system.posix_acl_access", acl)
        with self.assertRaisesRegex(lfs.Bloqueo, "ACL con GID 100"):
            gid.inventario(self.raiz)

    def test_reservas_y_referencias_numericas(self):
        self.archivo("usr/lib/sysusers.d/fixture.conf", "g systemd-journal 23\nu messagebus 18:18\n")
        regla = self.archivo("etc/udev/rules.d/fixture.rules", 'SUBSYSTEM=="input", GROUP="input"\n')
        gid.inventario(self.raiz)
        regla.write_text('SUBSYSTEM=="input", GROUP="16"\n')
        with self.assertRaisesRegex(lfs.Bloqueo, "Referencia numérica"):
            gid.inventario(self.raiz)
        regla.unlink()
        self.archivo("etc/sysusers.d/local.conf", "g extrano 101\n")
        with self.assertRaisesRegex(lfs.Bloqueo, "Reserva sysusers incompatible"):
            gid.inventario(self.raiz)

    def test_no_seguir_enlaces_de_archivos_fuera_de_raiz(self):
        (self.raiz / "enlace").symlink_to("/etc")
        gid.verificar_propiedad(self.raiz)

    def test_plan_exige_huella_exacta_y_modo_privado(self):
        bases, _ = gid.planificar(self.raiz)
        huella = gid.huella(bases, "fixture", (1, 2, 3), self.raiz, Path("/dev/fixture"))
        ruta = self.archivo("plan.json", json.dumps(huella), 0o600)
        gid.cargar_plan(ruta, huella)
        with self.assertRaisesRegex(lfs.Bloqueo, "repite el dry-run"):
            gid.cargar_plan(ruta, huella | {"uuid": "otro"})
        ruta.chmod(0o644)
        with self.assertRaisesRegex(lfs.Bloqueo, "inseguro"):
            gid.cargar_plan(ruta, huella)

    def test_aplicacion_sin_plan_no_escribe(self):
        plan = self.raiz / "ausente.json"
        argv = ["migrar", "--apply", "--root", str(self.raiz), "--device", str(self.raiz),
                "--uuid", "00000000-0000-0000-0000-000000000000", "--plan", str(plan)]
        with (patch.object(sys, "argv", argv), patch.object(lfs, "identidad", return_value=(1, 2, 3)),
              patch.object(lfs, "verificar_version", return_value=([], [])), patch.object(lfs, "verificar_init"),
              patch.object(gid, "ruta_plan", return_value=plan), patch.object(lfs, "aplicar") as aplicar):
            with self.assertRaises(FileNotFoundError):
                gid.main()
            aplicar.assert_not_called()

    def test_cli_dry_run_aplica_y_repite_sin_escrituras(self):
        dispositivo = self.raiz / "dispositivo"
        dispositivo.touch()
        ruta_plan = self.raiz / "fixture-plan.json"
        uuid = "00000000-0000-0000-0000-000000000000"
        argv = ["migrar", "--dry-run", "--root", str(self.raiz), "--device", str(dispositivo),
                "--uuid", uuid, "--plan", str(ruta_plan)]
        volumen = self.raiz.stat()
        identidad = volumen.st_dev, volumen.st_ino, 123
        inicial = gid.leer_bases(self.raiz)
        with (patch.object(sys, "argv", argv), patch.object(lfs, "identidad", return_value=identidad),
              patch.object(lfs, "verificar_version", return_value=([], [])), patch.object(lfs, "verificar_init"),
              patch.object(gid, "ruta_plan", side_effect=lambda _, ruta: ruta),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch("builtins.input", return_value=f"MIGRAR GID {uuid}") as confirmar,
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(gid.main(), 0)
            self.assertEqual(gid.leer_bases(self.raiz), inicial)
            argv[1] = "--apply"
            self.assertEqual(gid.main(), 0)
            argv[1] = "--dry-run"
            argv[-1] = str(self.raiz / "segundo-plan.json")
            self.assertEqual(gid.main(), 0)
            argv[1] = "--apply"
            self.assertEqual(gid.main(), 0)
        confirmar.assert_called_once()
        self.assertEqual(len(list(self.raiz.glob(".krn-010-respaldo-*"))), 1)
