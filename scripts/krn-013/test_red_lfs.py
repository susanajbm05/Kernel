"""Pruebas de la preparación offline de KRN-013."""

import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock

import red_lfs as red


def escribir(ruta, contenido, modo=0o644):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    os.chmod(ruta, modo)


def crear_raiz(base):
    raiz = Path(base)
    for nombre in ("etc", "etc/systemd", "etc/systemd/system",
                   "etc/systemd/network", "usr", "usr/lib", "usr/lib/systemd",
                   "usr/lib/systemd/system", "usr/bin", "usr/share",
                   "usr/share/zoneinfo", "usr/share/zoneinfo/America",
                   "var", "var/log"):
        (raiz / nombre).mkdir(parents=True, exist_ok=True)
    escribir(raiz / "etc/hostname", "onyx\n")
    escribir(raiz / "etc/hosts",
             "127.0.0.1\tlocalhost\n127.0.1.1\tonyx\n"
             "::1\tip6-localhost ip6-loopback\n")
    escribir(raiz / "etc/nsswitch.conf",
             "passwd: files systemd\n"
             "group: files systemd\n"
             "shadow: files systemd\n"
             "hosts: mymachines resolve [!UNAVAIL=return] files myhostname dns\n"
             "networks: files\n")
    escribir(raiz / "etc/passwd",
             "root:x:0:0:root:/root:/bin/bash\n"
             "systemd-network:x:76:76:systemd Network Management:/:/usr/sbin/nologin\n"
             "systemd-resolve:x:77:77:systemd Resolver:/:/usr/sbin/nologin\n"
             "systemd-timesync:x:78:78:systemd Time Synchronization:/:/usr/sbin/nologin\n"
             "kiara:x:1000:1000:Kiara:/home/kiara:/bin/bash\n")
    escribir(raiz / "etc/group",
             "root:x:0:\n"
             "systemd-journal:x:23:\n"
             "systemd-network:x:76:\n"
             "systemd-resolve:x:77:\n"
             "systemd-timesync:x:78:\n"
             "wheel:x:97:kiara\n"
             "kiara:x:1000:\n")
    escribir(raiz / "etc/os-release",
             'NAME="Linux From Scratch"\nVERSION_ID="13.1"\n'
             'PRETTY_NAME="Linux From Scratch 13.1-systemd"\n')
    escribir(raiz / "etc/machine-id", "0123456789abcdef0123456789abcdef\n")
    escribir(raiz / "usr/lib/libnss_resolve.so.2", "")
    escribir(raiz / "usr/lib/systemd/systemd", "")
    for binario in red.BINARIOS_SYSTEMD:
        escribir(raiz / "usr/lib/systemd" / binario, "")
    for herramienta in ("networkctl", "resolvectl", "timedatectl", "hostnamectl",
                        "localectl", "loginctl", "journalctl", "run0"):
        escribir(raiz / "usr/bin" / herramienta, "")
    escribir(raiz / "usr/share/zoneinfo/America/Tegucigalpa", "TZ")
    escribir(raiz / "usr/share/zoneinfo/UTC", "TZ")
    unidades = {
        "systemd-networkd.service":
            "[Unit]\nDescription=Network\n[Install]\n"
            "WantedBy=multi-user.target\n"
            "Also=systemd-networkd.socket systemd-network-generator.service "
            "systemd-networkd-wait-online.service\n"
            "Alias=dbus-org.freedesktop.network1.service\n",
        "systemd-networkd.socket":
            "[Unit]\nDescription=Network socket\n[Install]\nWantedBy=sockets.target\n",
        "systemd-network-generator.service":
            "[Unit]\nDescription=Generator\n[Install]\nWantedBy=sysinit.target\n",
        "systemd-networkd-wait-online.service":
            "[Unit]\nDescription=Wait online\n[Install]\n"
            "WantedBy=network-online.target\n",
        "systemd-resolved.service":
            "[Unit]\nDescription=Resolved\n[Install]\nWantedBy=sysinit.target\n"
            "Alias=dbus-org.freedesktop.resolve1.service\n"
            "Also=systemd-resolved-varlink.socket systemd-resolved-monitor.socket\n",
        "systemd-resolved-varlink.socket":
            "[Unit]\nDescription=Varlink\n[Install]\nWantedBy=sockets.target\n",
        "systemd-resolved-monitor.socket":
            "[Unit]\nDescription=Monitor\n[Install]\nWantedBy=sockets.target\n",
        "systemd-timesyncd.service":
            "[Unit]\nDescription=Timesync\n[Install]\nWantedBy=sysinit.target\n"
            "Alias=dbus-org.freedesktop.timesync1.service\n",
        "systemd-logind.service": "[Unit]\nDescription=Logind\n",
        "systemd-journald.service": "[Unit]\nDescription=Journald\n",
        "systemd-timedated.service": "[Unit]\nDescription=Timedated\n",
        "systemd-hostnamed.service": "[Unit]\nDescription=Hostnamed\n",
        "systemd-localed.service": "[Unit]\nDescription=Localed\n",
        "dbus.socket": "[Unit]\nDescription=DBus socket\n[Install]\n"
                       "WantedBy=sockets.target\n",
        "dbus.service": "[Unit]\nDescription=DBus\n",
    }
    for nombre, contenido in unidades.items():
        escribir(raiz / "usr/lib/systemd/system" / nombre, contenido)
    return raiz


def opciones(**cambios):
    valores = dict(
        hostname="onyx",
        interfaz="auto",
        dns=(),
        dns_respaldo=(),
        dominios=(),
        ntp=red.NTP_POR_DEFECTO,
        ntp_respaldo=red.NTP_RESPALDO_POR_DEFECTO,
        zona="America/Tegucigalpa",
        journal_persistente=True,
        habilitar_servicios=True,
    )
    valores.update(cambios)
    return red.Opciones(**valores)


class Base(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.raiz = crear_raiz(self.temporal.name)
        self.opts = opciones()

    def tearDown(self):
        self.temporal.cleanup()

    def plan(self, **cambios):
        return red.planificar(self.raiz, opciones(**cambios))

    def aplicar(self, plan=None):
        plan = plan or self.plan()
        self.assertEqual(plan.bloqueos, [])

        def validar():
            final = red.planificar(self.raiz, self.opts)
            self.assertEqual(final.bloqueos, [])
            self.assertEqual(final.cambios, {})
            self.assertEqual(final.directorios, [])

        return red.aplicar(self.raiz, plan, "uuid-de-prueba", lambda: None, validar)


class Planificacion(Base):
    def test_plan_limpio(self):
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertIn(red.RED, plan.cambios)
        self.assertIn(red.RESOLV, plan.cambios)
        self.assertIn(red.RESOLVED, plan.cambios)
        self.assertIn(red.TIMESYNC, plan.cambios)
        self.assertIn(red.LOCALTIME, plan.cambios)
        self.assertIn(red.ADJTIME, plan.cambios)
        self.assertIn(red.JOURNALD, plan.cambios)
        self.assertTrue(any(d.ruta == red.JOURNAL for d in plan.directorios))
        self.assertIn("Type=ether", plan.cambios[red.RED].datos.decode())
        self.assertIn("DHCP=ipv4", plan.cambios[red.RED].datos.decode())
        self.assertIn("DNSSEC=no", plan.cambios[red.RESOLVED].datos.decode())
        self.assertIn("NTP=0.pool.ntp.org", plan.cambios[red.TIMESYNC].datos.decode())
        self.assertIn("Storage=persistent", plan.cambios[red.JOURNALD].datos.decode())
        self.assertEqual(plan.cambios[red.RESOLV].destino, red.RESOLV_DESTINO)
        self.assertEqual(plan.cambios[red.LOCALTIME].destino,
                         "../usr/share/zoneinfo/America/Tegucigalpa")

    def test_plan_no_escribe(self):
        plan = self.plan()
        self.assertTrue(plan.cambios)
        self.assertFalse((self.raiz / red.RED).exists())
        self.assertFalse((self.raiz / red.RESOLV).exists())

    def test_interfaz_exacta(self):
        plan = self.plan(interfaz="enp0s3")
        self.assertEqual(plan.bloqueos, [])
        contenido = plan.cambios[red.RED].datos.decode()
        self.assertIn("Name=enp0s3", contenido)
        self.assertNotIn("Type=ether", contenido)

    def test_dns_y_ntp_personalizados(self):
        plan = self.plan(dns=("1.1.1.1", "9.9.9.9"),
                         dns_respaldo=("8.8.8.8",),
                         dominios=("onyx.local",),
                         ntp=("time.google.com",),
                         ntp_respaldo=("time.cloudflare.com",))
        self.assertEqual(plan.bloqueos, [])
        resuelto = plan.cambios[red.RESOLVED].datos.decode()
        self.assertIn("DNS=1.1.1.1 9.9.9.9", resuelto)
        self.assertIn("FallbackDNS=8.8.8.8", resuelto)
        self.assertIn("Domains=onyx.local", resuelto)
        tiempo = plan.cambios[red.TIMESYNC].datos.decode()
        self.assertIn("NTP=time.google.com", tiempo)
        self.assertIn("FallbackNTP=time.cloudflare.com", tiempo)

    def test_habilita_red_dns_tiempo_y_aliases(self):
        plan = self.plan()
        self.assertIn("etc/systemd/system/multi-user.target.wants/systemd-networkd.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/sysinit.target.wants/systemd-resolved.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/sysinit.target.wants/systemd-timesyncd.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/sockets.target.wants/systemd-networkd.socket",
                      plan.cambios)
        self.assertIn("etc/systemd/system/network-online.target.wants/"
                      "systemd-networkd-wait-online.service", plan.cambios)
        self.assertIn("etc/systemd/system/dbus-org.freedesktop.network1.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/dbus-org.freedesktop.resolve1.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/dbus-org.freedesktop.timesync1.service",
                      plan.cambios)
        self.assertIn("etc/systemd/system/sockets.target.wants/dbus.socket",
                      plan.cambios)
        self.assertFalse(any("systemd-logind.service" in nombre for nombre in plan.cambios))

    def test_no_habilitar_servicios(self):
        plan = self.plan(habilitar_servicios=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertFalse(any(nombre.startswith("etc/systemd/system/")
                             and nombre != red.RESOLVED for nombre in plan.cambios))
        self.assertTrue(any("Habilitación de servicios desactivada" in m
                            for m in plan.mensajes))

    def test_journal_desactivado(self):
        plan = self.plan(journal_persistente=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertFalse(any(d.ruta == red.JOURNAL for d in plan.directorios))
        self.assertTrue(any("Journal persistente desactivado" in m for m in plan.mensajes))

    def test_adjtime_local_avisa_sin_cambiarlo(self):
        escribir(self.raiz / "etc/adjtime", "0.0 0 0.0\n0\nLOCAL\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertNotIn(red.ADJTIME, plan.cambios)
        self.assertTrue(any("LOCAL" in m for m in plan.mensajes))

    def test_networkmanager_avisa(self):
        escribir(self.raiz / "usr/sbin/NetworkManager", "")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("NetworkManager" in m for m in plan.mensajes))

    def test_version_no_declarada_estricta(self):
        (self.raiz / "etc/os-release").unlink()
        plan = self.plan()
        self.assertTrue(any("No hay marcador" in b for b in plan.bloqueos))

    def test_version_no_declarada_solo_avisa(self):
        (self.raiz / "etc/os-release").unlink()
        plan = self.plan(requiere_version=False)
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("No hay marcador" in m for m in plan.mensajes))

    def test_version_contradictoria(self):
        escribir(self.raiz / "etc/os-release",
                 'NAME="Linux From Scratch"\nVERSION_ID="12.0"\n')
        plan = self.plan()
        self.assertTrue(any("13.1" in b for b in plan.bloqueos))

    def test_version_contradictoria_entre_fuentes(self):
        escribir(self.raiz / "etc/lfs-release", "13.1-systemd\n")
        escribir(self.raiz / "etc/os-release",
                 'NAME="Linux From Scratch"\nVERSION_ID="12.0"\n')
        plan = self.plan()
        self.assertTrue(any("13.1" in b for b in plan.bloqueos))


class Bloqueos(Base):
    def test_red_posterior_conflictiva(self):
        escribir(self.raiz / "etc/systemd/network/20-otra.network",
                 "[Match]\nType=ether\n[Network]\nDHCP=no\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("20-otra.network" in m for m in plan.mensajes))

    def test_red_anterior_solo_avisa(self):
        escribir(self.raiz / "etc/systemd/network/05-otra.network",
                 "[Match]\nType=ether\n[Network]\nDHCP=no\n")
        plan = self.plan()
        self.assertTrue(any("05-otra.network" in b for b in plan.bloqueos))

    def test_match_mac_sin_nombre_anterior_es_indeterminado(self):
        escribir(self.raiz / "etc/systemd/network/05-mac.network",
                 "[Match]\nMACAddress=aa:bb:cc:dd:ee:ff\n")
        plan = self.plan()
        self.assertTrue(any("indeterminado" in b and "05-mac" in b for b in plan.bloqueos))

    def test_match_driver_sin_nombre_anterior_es_indeterminado(self):
        escribir(self.raiz / "etc/systemd/network/05-driver.network",
                 "[Match]\nDriver=e1000\n")
        plan = self.plan()
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_path_sin_nombre_anterior_es_indeterminado(self):
        escribir(self.raiz / "etc/systemd/network/05-path.network",
                 "[Match]\nPath=pci-0000:*\n")
        plan = self.plan()
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_varios_criterios_conocidos_y_desconocidos(self):
        escribir(self.raiz / "etc/systemd/network/05-combinado.network",
                 "[Match]\nType=ether\nName=enp0s3\nMACAddress=aa:bb:cc:dd:ee:ff\n")
        plan = self.plan(interfaz="enp0s3")
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_incompatible_nombre_explicito_descarta(self):
        escribir(self.raiz / "etc/systemd/network/05-no.network",
                 "[Match]\nName=ens999\nDriver=e1000\n")
        plan = self.plan(interfaz="enp0s3")
        self.assertEqual(plan.bloqueos, [])
        self.assertFalse(any("05-no" in m for m in plan.mensajes))

    def test_match_incompatible_tipo_descarta(self):
        escribir(self.raiz / "etc/systemd/network/05-no.network",
                 "[Match]\nType=bridge\nMACAddress=aa:bb:cc:dd:ee:ff\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])

    def test_match_criterio_desconocido_no_se_ignora(self):
        escribir(self.raiz / "etc/systemd/network/05-unknown.network",
                 "[Match]\nProperty=ID_NET_MANAGED_BY=foo\n")
        plan = self.plan()
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_indeterminado_posterior_advierte(self):
        escribir(self.raiz / "etc/systemd/network/20-path.network",
                 "[Match]\nPath=pci-0000:*\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("indeterminado" in m and "20-path" in m for m in plan.mensajes))

    def test_match_multiple_criterios_cierran_incompatibilidad(self):
        self.assertIs(red._coincide_match({"Name": "ens999", "Path": "pci-*"},
                                          opciones(interfaz="enp0s3")), False)

    def test_match_repetido_no_descarta_sin_conocer_semantica(self):
        escribir(self.raiz / "etc/systemd/network/05-repetido.network",
                 "[Match]\nName=enp0s3\nName=ens999\n")
        plan = self.plan(interfaz="enp0s3")
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_varias_claves_repetidas_no_descartan(self):
        escribir(self.raiz / "etc/systemd/network/05-repetido.network",
                 "[Match]\nType=ether\nType=bridge\nName=enp0s3\nName=ens999\n")
        self.assertTrue(any("indeterminado" in b for b in self.plan().bloqueos))

    def test_match_tipo_con_interfaz_explicita_requiere_revision(self):
        escribir(self.raiz / "etc/systemd/network/05-tipo.network",
                 "[Match]\nType=bridge\nName=br0\n")
        plan = self.plan(interfaz="br0")
        self.assertTrue(any("indeterminado" in b for b in plan.bloqueos))

    def test_match_tipo_con_patron_puede_coincidir(self):
        self.assertIs(red._coincide_match({"Type": "eth*"}, opciones()), True)

    def test_match_vacio_puede_coincidir_con_todas(self):
        escribir(self.raiz / "etc/systemd/network/05-vacio.network",
                 "[Match]\n[Network]\nDHCP=no\n")
        plan = self.plan()
        self.assertTrue(any("05-vacio" in b for b in plan.bloqueos))

    def test_falta_resolved(self):
        (self.raiz / "usr/lib/systemd/system/systemd-resolved.service").unlink()
        plan = self.plan()
        self.assertTrue(any("systemd-resolved.service" in b for b in plan.bloqueos))

    def test_falta_cuenta_timesync(self):
        passwd = self.raiz / "etc/passwd"
        lineas = [linea for linea in passwd.read_text().splitlines()
                  if not linea.startswith("systemd-timesync:")]
        passwd.write_text("\n".join(lineas) + "\n")
        plan = self.plan()
        self.assertTrue(any("systemd-timesync" in b for b in plan.bloqueos))

    def test_falta_grupo_journal(self):
        group = self.raiz / "etc/group"
        lineas = [linea for linea in group.read_text().splitlines()
                  if not linea.startswith("systemd-journal:")]
        group.write_text("\n".join(lineas) + "\n")
        plan = self.plan()
        self.assertTrue(any("systemd-journal" in b for b in plan.bloqueos))

    def test_zona_inexistente(self):
        plan = self.plan(zona="America/NoExiste")
        self.assertTrue(any("zoneinfo" in b for b in plan.bloqueos))

    def test_nss_sin_resolve(self):
        escribir(self.raiz / "etc/nsswitch.conf",
                 "hosts: files myhostname dns\n")
        plan = self.plan()
        self.assertTrue(any("resolve" in b for b in plan.bloqueos))

    def test_nss_con_dns_antes_de_resolve(self):
        escribir(self.raiz / "etc/nsswitch.conf",
                 "hosts: files myhostname dns resolve\n")
        plan = self.plan()
        self.assertTrue(any("resolve antes de dns" in b for b in plan.bloqueos))

    def test_dropin_timesyncd_posterior(self):
        escribir(self.raiz / "etc/systemd/timesyncd.conf.d/95-otro.conf",
                 "[Time]\nNTP=192.0.2.10\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("95-otro.conf" in m for m in plan.mensajes))

    def test_dropin_journald_posterior(self):
        escribir(self.raiz / "etc/systemd/journald.conf.d/95-otro.conf",
                 "[Journal]\nStorage=volatile\n")
        plan = self.plan()
        self.assertTrue(any("95-otro.conf" in b for b in plan.bloqueos))

    def test_dropin_resolved_anterior_avisa(self):
        escribir(self.raiz / "etc/systemd/resolved.conf.d/50-otro.conf",
                 "[Resolve]\nDNS=192.0.2.53\n")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertTrue(any("50-otro.conf" in m for m in plan.mensajes))


    def test_resolved_posterior_dns_acumula(self):
        escribir(self.raiz / "etc/systemd/resolved.conf.d/95-otro.conf",
                 "[Resolve]\nDNS=192.0.2.53\nDomains=empresa.local\n")
        plan = self.plan(dns=("1.1.1.1",), dominios=("onyx.local",))
        self.assertEqual(plan.bloqueos, [])

    def test_resolved_posterior_lista_vacia_reinicia(self):
        escribir(self.raiz / "etc/systemd/resolved.conf.d/95-otro.conf",
                 "[Resolve]\nDNS=\n")
        plan = self.plan(dns=("1.1.1.1",))
        self.assertTrue(any("95-otro.conf" in b for b in plan.bloqueos))

    def test_resolved_posterior_reinicio_y_reposicion(self):
        escribir(self.raiz / "etc/systemd/resolved.conf.d/95-otro.conf",
                 "[Resolve]\nDNS=\nDNS=1.1.1.1 192.0.2.53\n")
        plan = self.plan(dns=("1.1.1.1",))
        self.assertEqual(plan.bloqueos, [])

    def test_resolved_fallback_y_dominios_reiniciados(self):
        escribir(self.raiz / "etc/systemd/resolved.conf.d/95-otro.conf",
                 "[Resolve]\nFallbackDNS=\nDomains=\n")
        plan = self.plan(dns_respaldo=("8.8.8.8",), dominios=("onyx.local",))
        self.assertTrue(any("FallbackDNS" in b or "Domains" in b for b in plan.bloqueos))

    def test_enlace_de_habilitacion_conflictivo(self):
        ruta = (self.raiz / "etc/systemd/system/multi-user.target.wants" /
                "systemd-networkd.service")
        ruta.parent.mkdir(parents=True)
        os.symlink("../../../../usr/lib/systemd/system/systemd-timesyncd.service", ruta)
        plan = self.plan()
        self.assertTrue(any("systemd-networkd.service" in b for b in plan.bloqueos))

    def test_dns_invalido(self):
        with self.assertRaises(red.Bloqueo):
            red.planificar(self.raiz, opciones(dns=("no-es-ip",)))

    def test_hostname_solicitado_distinto(self):
        plan = self.plan(hostname="otro")
        self.assertTrue(any("hostname" in b.lower() for b in plan.bloqueos))

    def test_raiz_con_etc_enlazado(self):
        otra = self.raiz / "etc-real"
        (self.raiz / "etc").rename(otra)
        os.symlink("etc-real", self.raiz / "etc")
        plan = self.plan()
        self.assertTrue(any("/etc" in b for b in plan.bloqueos))


class Aplicacion(Base):
    def test_aplicar_y_idempotencia(self):
        plan = self.plan()
        respaldo = self.aplicar(plan)
        self.assertTrue(respaldo.name.startswith(".krn-013-respaldo-"))
        self.assertTrue((respaldo / "manifiesto.json").is_file())
        self.assertTrue((self.raiz / red.RED).is_file())
        self.assertIn("DHCP=ipv4", (self.raiz / red.RED).read_text())
        self.assertTrue((self.raiz / red.RESOLV).is_symlink())
        self.assertEqual(os.readlink(self.raiz / red.RESOLV), red.RESOLV_DESTINO)
        self.assertTrue((self.raiz / red.LOCALTIME).is_symlink())
        self.assertEqual(os.readlink(self.raiz / red.LOCALTIME),
                         "../usr/share/zoneinfo/America/Tegucigalpa")
        self.assertTrue((self.raiz / red.ADJTIME).is_file())
        self.assertIn("UTC", (self.raiz / red.ADJTIME).read_text())
        self.assertTrue((self.raiz / red.JOURNAL).is_dir())
        final = red.planificar(self.raiz, self.opts)
        self.assertEqual(final.bloqueos, [])
        self.assertEqual(final.cambios, {})
        self.assertEqual(final.directorios, [])

    def test_resolv_regular_se_respalda(self):
        escribir(self.raiz / "etc/resolv.conf", "nameserver 192.0.2.1\n")
        plan = self.plan()
        respaldo = self.aplicar(plan)
        copias = list(respaldo.glob("*.bak"))
        self.assertTrue(any("nameserver 192.0.2.1" in copia.read_text() for copia in copias))
        self.assertTrue((self.raiz / red.RESOLV).is_symlink())

    def test_manifiesto_con_hashes(self):
        plan = self.plan()
        respaldo = self.aplicar(plan)
        manifiesto = json.loads((respaldo / "manifiesto.json").read_text())
        entradas = {entrada["ruta"]: entrada for entrada in manifiesto["archivos"]}
        entrada = entradas[red.RED]
        digest = hashlib.sha256((self.raiz / red.RED).read_bytes()).hexdigest()
        self.assertEqual(entrada["sha256_aplicado"], digest)
        self.assertEqual(entrada["modo_aplicado"], "0644")
        self.assertTrue(any(d["ruta"] == red.JOURNAL
                            for d in manifiesto["directorios_nuevos"]))

    def test_modos_de_archivos(self):
        plan = self.plan()
        self.aplicar(plan)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE((self.raiz / red.RED).stat().st_mode), 0o644)
            self.assertEqual(stat.S_IMODE((self.raiz / red.RESOLVED).stat().st_mode), 0o644)
            self.assertEqual(stat.S_IMODE((self.raiz / red.JOURNAL).stat().st_mode), 0o2755)

    def test_enlaces_absolutos_equivalentes(self):
        wants = self.raiz / "etc/systemd/system/sysinit.target.wants"
        wants.mkdir(parents=True)
        os.symlink("/usr/lib/systemd/system/systemd-resolved.service",
                   wants / "systemd-resolved.service")
        os.symlink("/run/systemd/resolve/stub-resolv.conf", self.raiz / "etc/resolv.conf")
        os.symlink("/usr/share/zoneinfo/America/Tegucigalpa", self.raiz / "etc/localtime")
        plan = self.plan()
        self.assertEqual(plan.bloqueos, [])
        self.assertNotIn("etc/systemd/system/sysinit.target.wants/systemd-resolved.service",
                         plan.cambios)
        self.assertNotIn(red.RESOLV, plan.cambios)
        self.assertNotIn(red.LOCALTIME, plan.cambios)

    def test_reversion_ante_fallo(self):
        plan = self.plan()
        original = red.escribir_archivo

        def fallar(ruta, cambio):
            if ruta.name == "90-onyx.conf" and "resolved" in str(ruta):
                raise OSError("fallo inyectado")
            return original(ruta, cambio)

        with mock.patch.object(red, "escribir_archivo", side_effect=fallar):
            with self.assertRaises(red.Bloqueo):
                red.aplicar(self.raiz, plan, "uuid", lambda: None, lambda: None)
        self.assertFalse((self.raiz / red.RED).exists())
        self.assertFalse((self.raiz / red.RESOLV).exists())
        self.assertFalse((self.raiz / red.RESOLVED).exists())
        self.assertTrue(list(self.raiz.glob(".krn-013-respaldo-*")))

    def test_reversion_restaura_resolv_regular(self):
        escribir(self.raiz / "etc/resolv.conf", "nameserver 192.0.2.1\n")
        plan = self.plan()
        original = red.escribir_archivo

        def fallar(ruta, cambio):
            if ruta.name == "10-onyx-dhcp.network":
                raise OSError("fallo inyectado")
            return original(ruta, cambio)

        with mock.patch.object(red, "escribir_archivo", side_effect=fallar):
            with self.assertRaises(red.Bloqueo):
                red.aplicar(self.raiz, plan, "uuid", lambda: None, lambda: None)
        self.assertEqual((self.raiz / "etc/resolv.conf").read_text(),
                         "nameserver 192.0.2.1\n")
        self.assertFalse((self.raiz / red.RED).exists())


class Unidades(unittest.TestCase):
    def test_seccion_install_con_continuacion(self):
        texto = ("[Unit]\nDescription=X\n[Install]\n"
                 "WantedBy=multi-user.target \\\n graphical.target\n"
                 "Alias=uno.service dos.service\n")
        claves = red.seccion_install(texto)
        self.assertEqual(claves["WantedBy"], ["multi-user.target", "graphical.target"])
        self.assertEqual(claves["Alias"], ["uno.service", "dos.service"])

    def test_normalizacion_lib_y_usr_lib(self):
        self.assertTrue(red.enlace_equivalente(
            "etc/systemd/system/multi-user.target.wants/foo.service",
            "/lib/systemd/system/bar.service",
            "../../../../usr/lib/systemd/system/bar.service"))
        self.assertFalse(red.enlace_equivalente(
            "etc/systemd/system/multi-user.target.wants/foo.service",
            "/lib/systemd/system/bar.service",
            "../../../../usr/lib/systemd/system/otro.service"))


if __name__ == "__main__":
    unittest.main()
