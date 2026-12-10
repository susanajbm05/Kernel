"""Preparación offline de red, DNS, tiempo y administración para LFS 13.1-systemd."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import fnmatch
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import posixpath
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Tuple, Union


INCIDENCIA = "KRN-013"
RED = "etc/systemd/network/10-onyx-dhcp.network"
RESOLVED = "etc/systemd/resolved.conf.d/90-onyx.conf"
RESOLV = "etc/resolv.conf"
RESOLV_DESTINO = "../run/systemd/resolve/stub-resolv.conf"
TIMESYNC = "etc/systemd/timesyncd.conf.d/90-onyx.conf"
JOURNALD = "etc/systemd/journald.conf.d/90-onyx.conf"
LOCALTIME = "etc/localtime"
ADJTIME = "etc/adjtime"
JOURNAL = "var/log/journal"

UNIDADES_RED = ("systemd-networkd.service", "systemd-resolved.service",
                "systemd-timesyncd.service")
UNIDADES_ADMIN = ("systemd-logind.service", "systemd-journald.service")
UNIDADES_ADMIN_OPCIONALES = ("systemd-timedated.service", "systemd-hostnamed.service",
                             "systemd-localed.service", "dbus.socket", "dbus.service")
BINARIOS_SYSTEMD = ("systemd-networkd", "systemd-resolved", "systemd-timesyncd",
                    "systemd-logind", "systemd-journald",
                    "systemd-network-generator", "systemd-networkd-wait-online")

NTP_POR_DEFECTO = ("0.pool.ntp.org", "1.pool.ntp.org",
                   "2.pool.ntp.org", "3.pool.ntp.org")
NTP_RESPALDO_POR_DEFECTO = ("time.cloudflare.com",)


class Bloqueo(Exception):
    """Hallazgo que impide aplicar el plan."""


def exigir(condicion, mensaje):
    if not condicion:
        raise Bloqueo(mensaje)


@dataclass(frozen=True)
class Opciones:
    hostname: Optional[str]
    interfaz: str
    dns: Tuple[str, ...]
    dns_respaldo: Tuple[str, ...]
    dominios: Tuple[str, ...]
    ntp: Tuple[str, ...]
    ntp_respaldo: Tuple[str, ...]
    zona: str
    journal_persistente: bool
    habilitar_servicios: bool
    requiere_version: bool = True


@dataclass(frozen=True)
class Estado:
    tipo: str
    datos: bytes = b""
    modo: int = 0
    uid: int = 0
    gid: int = 0
    destino: str = ""


@dataclass(frozen=True)
class CambioArchivo:
    datos: bytes
    modo: int
    uid: int = 0
    gid: int = 0


@dataclass(frozen=True)
class CambioEnlace:
    destino: str


Cambio = Union[CambioArchivo, CambioEnlace]


@dataclass(frozen=True)
class Directorio:
    ruta: str
    modo: int
    uid: int = 0
    gid: int = 0


@dataclass
class Plan:
    anteriores: Dict[str, Estado] = field(default_factory=dict)
    cambios: Dict[str, Cambio] = field(default_factory=dict)
    directorios: List[Directorio] = field(default_factory=list)
    bloqueos: List[str] = field(default_factory=list)
    mensajes: List[str] = field(default_factory=list)
    info: List[str] = field(default_factory=list)
    hostname: str = ""
    grupos: Dict[str, int] = field(default_factory=dict)
    cuentas: Dict[str, Tuple[int, int]] = field(default_factory=dict)


def componentes(relativa):
    ruta = Path(relativa)
    exigir(not ruta.is_absolute() and ".." not in ruta.parts and ruta.parts,
           f"Ruta administrada inválida: {relativa}.")
    return ruta.parts


def ruta_gestionada(raiz, relativa):
    """Devuelve la ruta sin seguir el enlace final y sin cruzar enlaces padre."""
    partes = componentes(relativa)
    actual = raiz
    for indice, parte in enumerate(partes):
        candidato = actual / parte
        if indice == len(partes) - 1:
            return candidato
        exigir(not candidato.is_symlink(), f"El padre de /{relativa} es un enlace.")
        if not candidato.exists():
            return raiz.joinpath(*partes)
        estado = candidato.lstat()
        exigir(stat.S_ISDIR(estado.st_mode),
               f"El padre de /{relativa} no es un directorio.")
        exigir(estado.st_dev == raiz.stat().st_dev,
               f"El padre de /{relativa} está fuera del volumen LFS.")
        if os.name == "posix":
            exigir(estado.st_uid == 0,
                   f"El padre de /{relativa} no pertenece a root.")
            exigir(not stat.S_IMODE(estado.st_mode) & 0o022,
                   f"El padre de /{relativa} permite escrituras ajenas a root.")
        actual = candidato
    return actual


def leer_estado(raiz, nombre):
    ruta = ruta_gestionada(raiz, nombre)
    try:
        estado = ruta.lstat()
    except FileNotFoundError:
        return Estado("ausente")
    if stat.S_ISLNK(estado.st_mode):
        return Estado("enlace", destino=os.readlink(ruta))
    exigir(stat.S_ISREG(estado.st_mode),
           f"/{nombre} no es un archivo regular ni un enlace.")
    exigir(estado.st_nlink == 1 and estado.st_dev == raiz.stat().st_dev,
           f"/{nombre} tiene enlaces duros o está fuera del volumen.")
    modo = stat.S_IMODE(estado.st_mode)
    if os.name == "posix":
        exigir(estado.st_uid == 0, f"/{nombre} no pertenece a root.")
        exigir(not modo & 0o022, f"/{nombre} permite escrituras ajenas a root.")
        try:
            exigir(not os.listxattr(ruta), f"/{nombre} tiene atributos extendidos.")
        except OSError:
            pass
    return Estado("archivo", ruta.read_bytes(), modo, estado.st_uid, estado.st_gid)


def normalizar_destino(nombre, destino):
    if destino.startswith("/"):
        ruta = posixpath.normpath(destino.lstrip("/"))
    else:
        ruta = posixpath.normpath(posixpath.join(posixpath.dirname(nombre), destino))
    if ruta.startswith("lib/"):
        ruta = "usr/" + ruta
    return ruta


def enlace_equivalente(nombre, actual, deseado):
    return normalizar_destino(nombre, actual) == normalizar_destino(nombre, deseado)


def agregar_archivo(plan, raiz, nombre, contenido, modo=0o644):
    anterior = plan.anteriores.get(nombre)
    if anterior is None:
        anterior = leer_estado(raiz, nombre)
        plan.anteriores[nombre] = anterior
    exigir(anterior.tipo != "enlace", f"/{nombre} es un enlace; revisar antes de escribir.")
    datos = contenido.encode("utf-8")
    if anterior.tipo == "archivo":
        modo_ok = os.name != "posix" or anterior.modo == modo
        if (datos == anterior.datos and modo_ok
                and anterior.uid == 0 and anterior.gid == 0):
            return
    plan.cambios[nombre] = CambioArchivo(datos, modo)


def agregar_enlace(plan, raiz, nombre, destino, permitir_archivo=False,
                   reemplazar_enlace=True):
    anterior = plan.anteriores.get(nombre)
    if anterior is None:
        anterior = leer_estado(raiz, nombre)
        plan.anteriores[nombre] = anterior
    if anterior.tipo == "enlace" and enlace_equivalente(nombre, anterior.destino, destino):
        return
    exigir(not (anterior.tipo == "enlace" and anterior.destino == "/dev/null"),
           f"/{nombre} está enmascarado; revisar antes de reemplazarlo.")
    exigir(anterior.tipo != "archivo" or permitir_archivo,
           f"/{nombre} es un archivo regular y no se reemplaza sin autorización explícita.")
    exigir(anterior.tipo != "enlace" or reemplazar_enlace,
           f"/{nombre} ya es un enlace a {anterior.destino}; revisar el conflicto.")
    plan.cambios[nombre] = CambioEnlace(destino)


def validar_directorio(raiz, relativa, permitir_grupo=False):
    ruta = raiz.joinpath(*Path(relativa).parts)
    if not ruta.exists() and not ruta.is_symlink():
        return False
    estado = ruta.lstat()
    exigir(stat.S_ISDIR(estado.st_mode) and not ruta.is_symlink(),
           f"/{relativa} no es un directorio directo.")
    exigir(estado.st_dev == raiz.stat().st_dev,
           f"/{relativa} está fuera del volumen LFS.")
    modo = stat.S_IMODE(estado.st_mode)
    if os.name == "posix":
        exigir(estado.st_uid == 0, f"/{relativa} no pertenece a root.")
        exigir(not modo & 0o002, f"/{relativa} permite escritura a terceros.")
        if not permitir_grupo:
            exigir(not modo & 0o020, f"/{relativa} permite escritura al grupo.")
    return True


def agregar_directorio(plan, raiz, relativa, modo=0o755, gid=0, permitir_grupo=False):
    partes = Path(relativa).parts
    for indice in range(1, len(partes) + 1):
        subruta = "/".join(partes[:indice])
        if any(item.ruta == subruta for item in plan.directorios):
            continue
        final = indice == len(partes)
        modo_sub = modo if final else 0o755
        gid_sub = gid if final else 0
        if validar_directorio(raiz, subruta, permitir_grupo):
            continue
        plan.directorios.append(Directorio(subruta, modo_sub, 0, gid_sub))


def leer_texto(raiz, nombre):
    anterior = leer_estado(raiz, nombre)
    if anterior.tipo == "ausente":
        return None
    exigir(anterior.tipo == "archivo", f"/{nombre} no es un archivo regular.")
    try:
        return anterior.datos.decode("utf-8")
    except UnicodeDecodeError:
        raise Bloqueo(f"/{nombre} no es texto UTF-8.") from None


def resolver_dentro(raiz, nombre):
    """Resuelve enlaces absolutos dentro de la raíz para lectura, sin salir de ella."""
    pendientes = [parte for parte in Path(nombre).parts if parte not in ("", ".")]
    partes = []
    saltos = 0
    while pendientes:
        parte = pendientes.pop(0)
        if parte == "..":
            if partes:
                partes.pop()
            continue
        candidato = raiz.joinpath(*partes, parte)
        if candidato.is_symlink():
            saltos += 1
            exigir(saltos <= 40, f"Bucle de enlaces en /{nombre}.")
            destino = os.readlink(candidato)
            if destino.startswith("/"):
                partes = []
            pendientes = [item for item in destino.split("/")
                          if item not in ("", ".")] + pendientes
        else:
            partes.append(parte)
    return raiz.joinpath(*partes)


def leer_texto_lectura(raiz, nombre):
    ruta = resolver_dentro(raiz, nombre)
    if not ruta.exists():
        return None
    exigir(ruta.is_file(), f"/{nombre} no es un archivo regular legible.")
    try:
        return ruta.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise Bloqueo(f"/{nombre} no es texto UTF-8.") from None


def validar_version(raiz, opciones, plan):
    fuentes = []
    for nombre in ("etc/lfs-release", "etc/os-release", "usr/lib/os-release",
                   "etc/lsb-release"):
        try:
            texto = leer_texto_lectura(raiz, nombre)
        except (Bloqueo, OSError) as error:
            plan.mensajes.append(f"No se pudo leer /{nombre}: {error}")
            continue
        if texto is not None:
            fuentes.append((nombre, texto))
    if not fuentes:
        mensaje = ("No hay marcador de versión LFS en la raíz. "
                   "Confirma la procedencia de la copia antes de aplicar.")
        if opciones.requiere_version:
            exigir(False, mensaje)
        plan.mensajes.append(mensaje)
        return
    declara_lfs = False
    versiones = set()
    for nombre, texto in fuentes:
        if nombre == "etc/lfs-release" and texto.strip():
            declara_lfs = True
            if "13.1" in texto:
                versiones.add("13.1")
        for linea in texto.splitlines():
            clave, separador, valor = linea.partition("=")
            if not separador:
                continue
            clave = clave.strip()
            valor = valor.strip().strip('"').strip("'")
            if clave in {"NAME", "PRETTY_NAME", "DISTRIB_ID", "ID"}:
                if "lfs" in valor.lower() or "linux from scratch" in valor.lower():
                    declara_lfs = True
            if clave in {"VERSION", "VERSION_ID", "DISTRIB_RELEASE"}:
                versiones.add(valor)
    if declara_lfs:
        exigir(versiones and all("13.1" in version for version in versiones),
               "La raíz declara LFS pero no identifica de forma coherente la versión 13.1.")
        plan.info.append("La raíz declara Linux From Scratch 13.1.")
    else:
        mensaje = ("Las fuentes de versión no declaran Linux From Scratch. "
                   "Se asume la base KRN-010; revisa la identidad de la copia.")
        if opciones.requiere_version:
            exigir(False, mensaje)
        plan.mensajes.append(mensaje)


def validar_entorno(raiz, opciones, plan):
    estado_raiz = raiz.stat()
    exigir(stat.S_ISDIR(estado_raiz.st_mode),
           "La raíz debe ser un directorio.")
    exigir(raiz != Path("/"), "La raíz debe ser distinta de /.")
    if os.name == "posix":
        exigir(estado_raiz.st_uid == 0, "La raíz LFS debe pertenecer a root.")
        exigir(not stat.S_IMODE(estado_raiz.st_mode) & 0o022,
               "La raíz LFS permite escrituras ajenas a root.")
    etc = raiz / "etc"
    estado_etc = etc.lstat()
    exigir(stat.S_ISDIR(estado_etc.st_mode) and not etc.is_symlink(),
           "/etc debe ser un directorio directo de la raíz.")
    for nombre in ("etc/systemd", "etc/systemd/system"):
        ruta = raiz.joinpath(*Path(nombre).parts)
        exigir(ruta.is_dir() and not ruta.is_symlink(),
               f"Falta el directorio base /{nombre}.")
    exigir((raiz / "usr/lib/systemd/system").is_dir()
           or (raiz / "lib/systemd/system").is_dir(),
           "Falta el directorio de unidades de systemd.")
    binario = None
    for candidato in ("usr/lib/systemd/systemd", "lib/systemd/systemd"):
        ruta = raiz.joinpath(*Path(candidato).parts)
        if ruta.is_file():
            binario = candidato
            break
    exigir(binario is not None, "No se encontró el binario de systemd en la raíz.")
    plan.info.append(f"Binario de systemd presente: /{binario}.")

    hostname = leer_texto(raiz, "etc/hostname")
    exigir(hostname is not None and hostname.strip(),
           "/etc/hostname está ausente o vacío.")
    hostname = hostname.strip()
    exigir(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", hostname)
           and hostname != "localhost", "El hostname de la raíz no es un nombre simple válido.")
    if opciones.hostname:
        exigir(hostname == opciones.hostname,
               f"El hostname de la raíz ({hostname}) difiere del solicitado "
               f"({opciones.hostname}).")
    plan.hostname = hostname
    plan.info.append(f"Hostname verificado: {hostname}.")

    hosts = leer_texto(raiz, "etc/hosts")
    if hosts is None:
        plan.mensajes.append("/etc/hosts está ausente; revisa la resolución local.")
    else:
        nombres = []
        for linea in hosts.splitlines():
            campos = linea.split("#", 1)[0].split()
            if len(campos) >= 2:
                nombres.extend(campo.lower() for campo in campos[1:])
        if hostname.lower() not in nombres:
            plan.mensajes.append(
                f"/etc/hosts no asocia el hostname {hostname}; revisa la resolución local.")


def validar_cuentas(raiz, _opciones, plan):
    passwd = leer_texto(raiz, "etc/passwd")
    group = leer_texto(raiz, "etc/group")
    exigir(passwd is not None, "/etc/passwd está ausente.")
    exigir(group is not None, "/etc/group está ausente.")
    cuentas = {}
    for numero, linea in enumerate(passwd.splitlines(), 1):
        if not linea or linea.startswith("#"):
            continue
        campos = linea.split(":")
        exigir(len(campos) == 7, f"Línea {numero} inválida en /etc/passwd.")
        exigir(re.fullmatch(r"[A-Za-z0-9_.-]+", campos[0]),
               f"Nombre de cuenta inválido en /etc/passwd, línea {numero}.")
        try:
            uid, gid = int(campos[2]), int(campos[3])
        except ValueError:
            raise Bloqueo(f"UID o GID inválido en /etc/passwd, línea {numero}.") from None
        cuentas[campos[0]] = (uid, gid)
    grupos = {}
    for numero, linea in enumerate(group.splitlines(), 1):
        if not linea or linea.startswith("#"):
            continue
        campos = linea.split(":")
        exigir(len(campos) == 4, f"Línea {numero} inválida en /etc/group.")
        exigir(re.fullmatch(r"[A-Za-z0-9_.-]+", campos[0]),
               f"Nombre de grupo inválido en /etc/group, línea {numero}.")
        try:
            grupos[campos[0]] = int(campos[2])
        except ValueError:
            raise Bloqueo(f"GID inválido en /etc/group, línea {numero}.") from None
    for cuenta in ("systemd-network", "systemd-resolve", "systemd-timesync"):
        exigir(cuenta in cuentas,
               f"Falta la cuenta {cuenta}; systemd no podrá iniciar el servicio correspondiente.")
    exigir("root" in cuentas and cuentas["root"][0] == 0,
           "/etc/passwd no define root con UID 0.")
    for cuenta in ("systemd-network", "systemd-resolve", "systemd-timesync"):
        exigir(cuentas[cuenta][1] in grupos.values(),
               f"El GID primario de {cuenta} no existe en /etc/group.")
    exigir("systemd-journal" in grupos,
           "Falta el grupo systemd-journal; no se puede preparar el journal persistente.")
    plan.cuentas = cuentas
    plan.grupos = grupos
    plan.info.append("Cuentas systemd-network, systemd-resolve y systemd-timesync presentes.")
    plan.info.append("Grupo systemd-journal presente.")


def validar_nss(raiz, _opciones, plan):
    texto = leer_texto(raiz, "etc/nsswitch.conf")
    exigir(texto is not None, "/etc/nsswitch.conf está ausente.")
    linea_hosts = [linea for linea in texto.splitlines()
                   if linea.split("#", 1)[0].strip().startswith("hosts:")]
    exigir(len(linea_hosts) == 1, "La regla hosts de /etc/nsswitch.conf falta o está duplicada.")
    regla = linea_hosts[0].split("#", 1)[0].split(":", 1)[1].split()
    exigir("resolve" in regla,
           "La regla hosts de NSS no incluye resolve; systemd-resolved no se usaría.")
    exigir("dns" in regla,
           "La regla hosts de NSS no incluye dns.")
    exigir(regla.index("resolve") < regla.index("dns"),
           "La regla hosts de NSS debe colocar resolve antes de dns.")
    if "files" not in regla:
        plan.mensajes.append("La regla hosts de NSS no incluye files; revisa la política local.")
    modulo = None
    for candidato in ("usr/lib/libnss_resolve.so.2", "lib/libnss_resolve.so.2",
                      "usr/lib64/libnss_resolve.so.2", "lib64/libnss_resolve.so.2"):
        ruta = raiz.joinpath(*Path(candidato).parts)
        if ruta.is_file():
            modulo = candidato
            break
    exigir(modulo is not None, "Falta libnss_resolve.so.2; systemd-resolved no resolvería por NSS.")
    plan.info.append(f"Regla hosts de NSS con resolve y módulo /{modulo}.")


def buscar_unidad(raiz, unidad):
    for base in ("etc/systemd/system", "run/systemd/system",
                 "usr/local/lib/systemd/system", "usr/lib/systemd/system",
                 "lib/systemd/system"):
        ruta = raiz.joinpath(*Path(base).parts) / unidad
        if ruta.is_symlink():
            destino = os.readlink(ruta)
            exigir(destino != "/dev/null", f"La unidad {unidad} está enmascarada en /{base}.")
            return f"{base}/{unidad}", ruta
        if ruta.is_file():
            return f"{base}/{unidad}", ruta
    return None, None


def seccion_install(texto):
    """Devuelve las claves de [Install] con continuaciones resueltas."""
    claves = {}
    seccion = None
    acumulada = ""
    for linea in texto.splitlines():
        if acumulada:
            linea = acumulada + linea.strip()
            acumulada = ""
        if linea.rstrip().endswith("\\"):
            acumulada = linea.rstrip()[:-1].rstrip() + " "
            continue
        limpia = linea.split("#", 1)[0].strip()
        if not limpia:
            continue
        if limpia.startswith("[") and limpia.endswith("]"):
            seccion = limpia[1:-1].strip()
            continue
        if seccion != "Install" or "=" not in limpia:
            continue
        clave, valor = limpia.split("=", 1)
        clave, valor = clave.strip(), valor.strip()
        if valor:
            claves.setdefault(clave, []).extend(valor.split())
    exigir(not acumulada, "Una directiva de unidad termina en continuación incompleta.")
    return claves


def recorrer_unidades(raiz, _opciones, plan):
    """Valida unidades y binarios de red, DNS, tiempo y administración."""
    for unidad in UNIDADES_RED + UNIDADES_ADMIN:
        relativa, _ruta = buscar_unidad(raiz, unidad)
        exigir(relativa is not None, f"Falta la unidad {unidad}.")
        plan.info.append(f"Unidad presente: /{relativa}.")
    for unidad in UNIDADES_ADMIN_OPCIONALES:
        relativa, _ruta = buscar_unidad(raiz, unidad)
        if relativa is None:
            plan.mensajes.append(
                f"Unidad opcional {unidad} ausente; las herramientas de administración "
                "o D-Bus pueden quedar limitadas.")
        else:
            plan.info.append(f"Unidad presente: /{relativa}.")
    for binario in BINARIOS_SYSTEMD:
        encontrado = None
        for base in ("usr/lib/systemd", "lib/systemd"):
            ruta = raiz.joinpath(*Path(base).parts) / binario
            if ruta.is_file():
                encontrado = f"{base}/{binario}"
                break
        exigir(encontrado is not None, f"Falta el binario /usr/lib/systemd/{binario}.")
        plan.info.append(f"Binario presente: /{encontrado}.")


def validar_herramientas(raiz, _opciones, plan):
    herramientas = ("networkctl", "resolvectl", "timedatectl", "hostnamectl",
                    "localectl", "loginctl", "journalctl")
    for herramienta in herramientas:
        encontrada = None
        for base in ("usr/bin", "bin"):
            ruta = raiz.joinpath(*Path(base).parts) / herramienta
            if ruta.is_file():
                encontrada = f"{base}/{herramienta}"
                break
        if encontrada is None:
            plan.mensajes.append(f"Falta /usr/bin/{herramienta}; revisa la instalación de systemd.")
        else:
            plan.info.append(f"Herramienta presente: /{encontrada}.")
    elevacion = None
    for candidato in ("usr/bin/run0", "usr/bin/sudo", "usr/bin/su", "bin/su"):
        ruta = raiz.joinpath(*Path(candidato).parts)
        if ruta.is_file():
            elevacion = candidato
            break
    if elevacion is None:
        plan.mensajes.append(
            "No se encontró run0, sudo ni su; la administración local dependerá de root.")
    else:
        plan.info.append(f"Elevación local disponible: /{elevacion}.")
    wheel = plan.grupos.get("wheel")
    miembros = []
    texto_group = leer_texto(raiz, "etc/group") or ""
    for linea in texto_group.splitlines():
        campos = linea.split(":")
        if len(campos) == 4 and campos[0] == "wheel":
            miembros = [nombre for nombre in campos[3].split(",") if nombre]
    if wheel is not None and miembros:
        plan.info.append(f"Grupo wheel (GID {wheel}) con miembros: {', '.join(miembros)}.")
    else:
        plan.mensajes.append(
            "El grupo wheel no tiene miembros o no existe; la administración local "
            "queda en root/run0.")
    machine_id = (leer_texto(raiz, "etc/machine-id") or "").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", machine_id):
        plan.mensajes.append(
            "/etc/machine-id ausente o inválido; systemd-journald puede rechazar el arranque.")
    else:
        plan.info.append("/etc/machine-id presente.")
    for candidato in ("usr/sbin/NetworkManager", "usr/bin/NetworkManager",
                      "sbin/NetworkManager"):
        if raiz.joinpath(*Path(candidato).parts).is_file():
            plan.mensajes.append(
                f"NetworkManager presente en /{candidato}; KRN-013 usa systemd-networkd. "
                "Deshabilita uno de los dos para evitar conflictos.")
            break


def _claves_match(contenido):
    seccion = None
    claves = {}
    for linea in contenido.splitlines():
        limpia = linea.split("#", 1)[0].strip()
        if not limpia:
            continue
        if limpia.startswith("[") and limpia.endswith("]"):
            seccion = limpia[1:-1].strip()
            continue
        if seccion != "Match" or "=" not in limpia:
            continue
        clave, valor = limpia.split("=", 1)
        clave = clave.strip()
        if clave in claves:
            # No deducir incompatibilidad de una línea anterior descartada:
            # el tratamiento de asignaciones repetidas depende de la directiva.
            claves.setdefault("__RepeatedMatchKey__", set()).add(clave)
        claves[clave] = valor.strip()
    return claves


def _coincide_match(claves, opciones):
    """Resultado trivalente: True, False o None (requiere revisar interfaz).

    Una negación o un criterio no modelado no prueba incompatibilidad. Si un
    criterio conocido es definitivamente falso, toda la conjunción es falsa.
    """
    if not claves:
        # systemd-networkd permite Match vacío: puede aplicar a toda interfaz.
        return True
    indeterminado = False
    repetidas = claves.get("__RepeatedMatchKey__", set())
    criterios_conocidos = {"Type", "Name"}
    for clave, valor in claves.items():
        if clave not in criterios_conocidos:
            # MACAddress, Driver y Path requieren datos efectivos de la NIC;
            # también cubre claves nuevas en futuras versiones de systemd.
            indeterminado = True
            continue
        if clave in repetidas:
            indeterminado = True
            continue
        patrones = valor.split()
        if not patrones or any(x.startswith("!") for x in patrones):
            indeterminado = True
            continue
        if clave == "Type":
            # La configuración que genera KRN-013 con auto usa Type=ether.
            # Otros tipos no pueden satisfacer la interfaz ethernet objetivo.
            if opciones.interfaz != "auto":
                indeterminado = True
            elif not any(fnmatch.fnmatchcase("ether", patron) for patron in patrones):
                return False
        elif opciones.interfaz == "auto":
            indeterminado = True
        elif not any(fnmatch.fnmatchcase(opciones.interfaz, patron)
                     for patron in patrones):
            return False
    return None if indeterminado else True


def validar_conflictos_red(raiz, opciones, plan):
    """El PRIMER archivo .network que coincide gana, sin sobreescritura posterior.

    La evaluación de Match es conservadora para patrones no modelados: en ese
    caso no se promete compatibilidad y se exige revisión antes de aplicar.
    """
    nuestro = RED
    encontrados = {}
    # El mismo nombre en /etc sustituye a /run y /usr/lib.
    for base in ("usr/lib/systemd/network", "run/systemd/network",
                 "etc/systemd/network"):
        directorio = raiz.joinpath(*Path(base).parts)
        if not directorio.is_dir() or directorio.is_symlink():
            continue
        for ruta in directorio.glob("*.network"):
            encontrados[ruta.name] = (base, ruta)
    for nombre, (base, ruta) in sorted(encontrados.items()):
        relativa = f"{base}/{nombre}"
        if relativa == nuestro:
            continue
        if ruta.is_symlink() or not ruta.is_file():
            plan.mensajes.append(f"/{relativa} no es un archivo regular; revisar.")
            continue
        claves = _claves_match(ruta.read_text(encoding="utf-8", errors="replace"))
        coincidencia = _coincide_match(claves, opciones)
        if coincidencia is False:
            continue
        indeterminado = coincidencia is None
        if nombre < Path(nuestro).name:
            if indeterminado:
                exigir(False,
                       f"/{relativa} tiene [Match] indeterminado y prioridad anterior "
                       f"a /{nuestro}; exige revisión de la interfaz real antes de aplicar.")
            exigir(False,
                   f"/{relativa} coincide y tiene prioridad anterior a /{nuestro}; "
                   "systemd-networkd ignoraría nuestra configuración DHCP.")
        elif nombre == Path(nuestro).name:
            plan.mensajes.append(
                f"/{relativa} comparte nombre con /{nuestro}; /etc tiene prioridad; "
                "verifica el archivo efectivo.")
        elif indeterminado:
            plan.mensajes.append(
                f"/{relativa} tiene [Match] indeterminado, pero es posterior "
                f"a /{nuestro}; revisa interfaz y prioridad real.")
        else:
            plan.mensajes.append(
                f"/{relativa} coincide pero es posterior a /{nuestro}; "
                "systemd-networkd ignora ese archivo para la interfaz.")


def claves_seccion(texto, seccion_buscada):
    seccion = None
    claves = {}
    for linea in texto.splitlines():
        limpia = linea.split("#", 1)[0].strip()
        if not limpia:
            continue
        if limpia.startswith("[") and limpia.endswith("]"):
            seccion = limpia[1:-1].strip()
            continue
        if seccion != seccion_buscada or "=" not in limpia:
            continue
        clave, valor = limpia.split("=", 1)
        claves.setdefault(clave.strip(), []).append(valor.strip())
    return claves


def validar_conflictos_dropins(raiz, opciones, plan):
    """Evalúa listas acumulativas y sus reinicios; escalares usan último valor.

    Los fragmentos del mismo nombre se sustituyen según prioridad de directorio.
    Esta inspección no reemplaza la comprobación del estado efectivo al arrancar.
    """
    casos = (
        ("resolved.conf.d", "Resolve", {"DNS", "FallbackDNS", "Domains"},
         RESOLVED, contenido_resolved(opciones)),
        ("timesyncd.conf.d", "Time", {"NTP", "FallbackNTP"},
         TIMESYNC, contenido_timesyncd(opciones)),
        ("journald.conf.d", "Journal", {"Storage"}, JOURNALD,
         "[Journal]\nStorage=persistent\n" if opciones.journal_persistente else "[Journal]\n"),
    )
    for subdirectorio, seccion, claves_interes, nuestro, contenido_propio in casos:
        archivos = {}
        for base in ("usr/lib/systemd", "lib/systemd", "run/systemd",
                     "etc/systemd"):
            directorio = raiz.joinpath(*Path(base).parts, subdirectorio)
            if not directorio.is_dir() or directorio.is_symlink():
                continue
            for ruta in directorio.glob("*.conf"):
                archivos[ruta.name] = (f"{base}/{subdirectorio}/{ruta.name}", ruta)
        nombre_propio = Path(nuestro).name
        archivos[nombre_propio] = (nuestro, None)
        acumulado = {k: [] for k in claves_interes}
        origen_ultimo = {k: nuestro for k in claves_interes}
        esperado = claves_seccion(contenido_propio, seccion)
        scalar = seccion == "Journal"
        for nombre in sorted(archivos):
            relativa, ruta = archivos[nombre]
            if ruta is None:
                claves = esperado
            elif ruta.is_symlink() or not ruta.is_file():
                plan.mensajes.append(f"/{relativa} no es archivo regular; revisar.")
                continue
            else:
                claves = claves_seccion(
                    ruta.read_text(encoding="utf-8", errors="replace"), seccion)
            for clave in claves_interes:
                for valor in claves.get(clave, []):
                    origen_ultimo[clave] = relativa
                    if scalar:
                        acumulado[clave] = [valor]
                    elif not valor:
                        acumulado[clave] = []
                    else:
                        acumulado[clave].extend(valor.split())
            if ruta is not None and (claves.keys() & claves_interes):
                plan.mensajes.append(
                    f"/{relativa}: se evaluaron directivas {seccion} "
                    "por orden, incluidas listas y reinicios vacíos.")
        for clave in claves_interes:
            valores_propios = []
            for valor in esperado.get(clave, []):
                if scalar:
                    valores_propios = [valor]
                elif not valor:
                    valores_propios = []
                else:
                    valores_propios.extend(valor.split())
            if valores_propios and any(v not in acumulado[clave] for v in valores_propios):
                exigir(False,
                       f"{subdirectorio}: {origen_ultimo[clave]} modifica {clave} y pierde valores de /{nuestro} "
                       "por un reinicio o una sobreescritura posterior.")


def contenido_red(opciones):
    if opciones.interfaz == "auto":
        match = "Type=ether"
    else:
        match = f"Name={opciones.interfaz}"
    return (
        "# KRN-013 - ONYX OS\n"
        "# Red IPv4 por DHCP para systemd-networkd.\n"
        "# Archivo administrado por scripts/krn-013. No editar a mano.\n"
        "[Match]\n"
        f"{match}\n"
        "\n"
        "[Network]\n"
        "DHCP=ipv4\n"
        "\n"
        "[DHCPv4]\n"
        "UseDomains=true\n"
    )


def contenido_resolved(opciones):
    lineas = [
        "# KRN-013 - ONYX OS",
        "# DNS gestionado por systemd-resolved. LFS 13.1 compila systemd con",
        "# -Ddefault-dnssec=no; no se habilita validación DNSSEC.",
        "[Resolve]",
        "DNSSEC=no",
        "Cache=yes",
        "DNSStubListener=yes",
    ]
    if opciones.dns:
        lineas.append("DNS=" + " ".join(opciones.dns))
    if opciones.dns_respaldo:
        lineas.append("FallbackDNS=" + " ".join(opciones.dns_respaldo))
    if opciones.dominios:
        lineas.append("Domains=" + " ".join(opciones.dominios))
    return "\n".join(lineas) + "\n"


def contenido_timesyncd(opciones):
    lineas = ["# KRN-013 - ONYX OS", "[Time]"]
    if opciones.ntp:
        lineas.append("NTP=" + " ".join(opciones.ntp))
    if opciones.ntp_respaldo:
        lineas.append("FallbackNTP=" + " ".join(opciones.ntp_respaldo))
    return "\n".join(lineas) + "\n"


def planificar_red(raiz, opciones, plan):
    agregar_directorio(plan, raiz, "etc/systemd/network")
    agregar_archivo(plan, raiz, RED, contenido_red(opciones), 0o644)
    agregar_enlace(plan, raiz, RESOLV, RESOLV_DESTINO, permitir_archivo=True)
    plan.info.append(
        "systemd-resolved crea /run/systemd/resolve/stub-resolv.conf al arrancar; "
        "el enlace /etc/resolv.conf queda sin destino hasta ese momento.")
    agregar_directorio(plan, raiz, "etc/systemd/resolved.conf.d")
    agregar_archivo(plan, raiz, RESOLVED, contenido_resolved(opciones), 0o644)


def validar_zona(raiz, zona):
    exigir(re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", zona),
           f"Zona horaria inválida: {zona}.")
    ruta = ruta_gestionada(raiz, f"usr/share/zoneinfo/{zona}")
    exigir(ruta.is_file(),
           f"No existe /usr/share/zoneinfo/{zona} en la raíz LFS.")
    return "../usr/share/zoneinfo/" + zona


def validar_adjtime(raiz, plan):
    texto = leer_texto(raiz, ADJTIME)
    if texto is None:
        return
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    exigir(lineas, "/etc/adjtime existe pero está vacío.")
    ultima = lineas[-1].upper()
    exigir(ultima in {"UTC", "LOCAL"},
           "/etc/adjtime no declara UTC ni LOCAL en su última línea.")
    if ultima == "LOCAL":
        plan.mensajes.append(
            "/etc/adjtime declara el reloj de hardware en LOCAL; "
            "systemd-timesyncd no actualizará el RTC. Revisa timedatectl set-local-rtc.")


def planificar_tiempo(raiz, opciones, plan):
    destino_zona = validar_zona(raiz, opciones.zona)
    agregar_directorio(plan, raiz, "etc/systemd/timesyncd.conf.d")
    agregar_archivo(plan, raiz, TIMESYNC, contenido_timesyncd(opciones), 0o644)
    agregar_enlace(plan, raiz, LOCALTIME, destino_zona, permitir_archivo=True)
    if leer_estado(raiz, ADJTIME).tipo == "ausente":
        agregar_archivo(plan, raiz, ADJTIME, "0.0 0 0.0\n0\nUTC\n", 0o644)
        plan.info.append("/etc/adjtime se creará con el reloj de hardware en UTC.")
    else:
        validar_adjtime(raiz, plan)


def planificar_journal(raiz, opciones, plan):
    if not opciones.journal_persistente:
        plan.mensajes.append(
            "Journal persistente desactivado por opción; los registros de arranque "
            "quedarán en /run si /var/log/journal no existe.")
        return
    agregar_directorio(plan, raiz, JOURNAL, 0o2755, plan.grupos["systemd-journal"],
                       permitir_grupo=True)
    agregar_directorio(plan, raiz, "etc/systemd/journald.conf.d")
    agregar_archivo(
        plan, raiz, JOURNALD,
        "# KRN-013 - ONYX OS\n"
        "[Journal]\n"
        "Storage=persistent\n",
        0o644)
    plan.info.append(
        "Journal persistente: /var/log/journal y Storage=persistent en journald.")


def planificar_unidad(raiz, plan, unidad, visitadas):
    if unidad in visitadas:
        return
    visitadas.add(unidad)
    relativa, ruta = buscar_unidad(raiz, unidad)
    exigir(relativa is not None, f"Falta la unidad {unidad} al habilitar servicios.")
    claves = seccion_install(ruta.read_text(encoding="utf-8", errors="replace"))
    if not claves:
        plan.info.append(
            f"{unidad} no tiene [Install]; se activa por D-Bus, socket o dependencia.")
        return
    for destino in claves.get("WantedBy", []):
        nombre = f"etc/systemd/system/{destino}.wants/{unidad}"
        agregar_directorio(plan, raiz, f"etc/systemd/system/{destino}.wants")
        agregar_enlace(plan, raiz, nombre, posixpath.relpath(
            relativa, posixpath.dirname(nombre)), reemplazar_enlace=False)
    for destino in claves.get("RequiredBy", []):
        nombre = f"etc/systemd/system/{destino}.requires/{unidad}"
        agregar_directorio(plan, raiz, f"etc/systemd/system/{destino}.requires")
        agregar_enlace(plan, raiz, nombre, posixpath.relpath(
            relativa, posixpath.dirname(nombre)), reemplazar_enlace=False)
    for alias in claves.get("Alias", []):
        nombre = f"etc/systemd/system/{alias}"
        agregar_enlace(plan, raiz, nombre, posixpath.relpath(
            relativa, posixpath.dirname(nombre)), reemplazar_enlace=False)
    for adicional in claves.get("Also", []):
        planificar_unidad(raiz, plan, adicional, visitadas)


def planificar_servicios(raiz, opciones, plan):
    for unidad in UNIDADES_ADMIN:
        relativa, _ruta = buscar_unidad(raiz, unidad)
        if relativa is not None:
            plan.info.append(f"{unidad} presente; no requiere enlace de enable.")
    if not opciones.habilitar_servicios:
        plan.mensajes.append(
            "Habilitación de servicios desactivada por opción; los enlaces existentes no se modifican.")
        return
    visitadas = set()
    for unidad in UNIDADES_RED:
        planificar_unidad(raiz, plan, unidad, visitadas)
    relativa_dbus, _ruta_dbus = buscar_unidad(raiz, "dbus.socket")
    if relativa_dbus is not None:
        planificar_unidad(raiz, plan, "dbus.socket", visitadas)
    else:
        plan.mensajes.append(
            "dbus.socket no está instalado; timedated, hostnamed y localed "
            "pueden no estar disponibles.")


def validar_opciones(opciones):
    if opciones.hostname:
        exigir(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                            opciones.hostname) and opciones.hostname != "localhost",
               f"Hostname simple inválido: {opciones.hostname}.")
    exigir(opciones.interfaz == "auto" or
           re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}", opciones.interfaz),
           f"Nombre de interfaz inválido: {opciones.interfaz}.")
    for direccion in opciones.dns + opciones.dns_respaldo:
        try:
            ipaddress.ip_address(direccion)
        except ValueError:
            raise Bloqueo(f"Dirección DNS inválida: {direccion}.") from None
    for dominio in opciones.dominios:
        exigir(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", dominio),
               f"Dominio de búsqueda inválido: {dominio}.")
    exigir(opciones.ntp or opciones.ntp_respaldo,
           "Define al menos un servidor NTP o de respaldo.")
    for servidor in opciones.ntp + opciones.ntp_respaldo:
        exigir(re.fullmatch(r"[A-Za-z0-9:.\[\]-]+", servidor),
               f"Servidor NTP inválido: {servidor}.")


def planificar(raiz, opciones):
    plan = Plan()
    validar_opciones(opciones)
    for validacion in (validar_version, validar_entorno, validar_cuentas,
                       validar_nss, recorrer_unidades, validar_herramientas,
                       validar_conflictos_red, validar_conflictos_dropins):
        try:
            validacion(raiz, opciones, plan)
        except (Bloqueo, OSError) as error:
            plan.bloqueos.append(str(error))
    if plan.bloqueos:
        return plan
    try:
        planificar_red(raiz, opciones, plan)
        planificar_tiempo(raiz, opciones, plan)
        planificar_journal(raiz, opciones, plan)
        planificar_servicios(raiz, opciones, plan)
    except (Bloqueo, OSError) as error:
        plan.bloqueos.append(str(error))
    return plan


def describir_cambio(nombre, cambio):
    if isinstance(cambio, CambioEnlace):
        return f"Crear o actualizar enlace /{nombre} -> {cambio.destino}."
    return f"Crear o actualizar /{nombre} ({cambio.modo:04o})."


def imprimir_plan(plan):
    for detalle in plan.info:
        print(f"[OK] {detalle}")
    for mensaje in plan.mensajes:
        print(f"[REVISAR] {mensaje}")
    for bloqueo in plan.bloqueos:
        print(f"[BLOQUEADO] {bloqueo}")
    for directorio in plan.directorios:
        print(f"[PLAN] Crear directorio /{directorio.ruta} ({directorio.modo:04o}).")
    for nombre, cambio in plan.cambios.items():
        print(f"[PLAN] {describir_cambio(nombre, cambio)}")
    if not plan.cambios and not plan.bloqueos:
        print("[PLAN] Sin cambios de archivos ni enlaces.")


def sincronizar(ruta):
    if os.name == "posix":
        descriptor = os.open(ruta, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def propietario(destino, uid, gid):
    if os.name == "posix":
        os.chown(destino, uid, gid)


def escribir_archivo(ruta, cambio):
    fd, temporal = tempfile.mkstemp(prefix=".krn-013-", dir=ruta.parent)
    try:
        with os.fdopen(fd, "wb") as salida:
            salida.write(cambio.datos)
            salida.flush()
            propietario(temporal, cambio.uid, cambio.gid)
            os.chmod(temporal, cambio.modo)
            os.fsync(salida.fileno())
        os.replace(temporal, ruta)
        sincronizar(ruta.parent)
    finally:
        if os.path.lexists(temporal):
            os.unlink(temporal)


def crear_enlace(ruta, destino):
    temporal = ruta.parent / f".krn-013-enlace-{os.getpid()}-{time.time_ns()}"
    try:
        os.symlink(destino, temporal)
        os.replace(temporal, ruta)
        sincronizar(ruta.parent)
    finally:
        if os.path.lexists(temporal):
            os.unlink(temporal)


def crear_directorio(ruta, directorio):
    ruta.mkdir(mode=directorio.modo)
    propietario(ruta, directorio.uid, directorio.gid)
    os.chmod(ruta, directorio.modo)
    sincronizar(ruta.parent)


def igual_a_aplicado(nombre, estado, cambio):
    if isinstance(cambio, CambioEnlace):
        return estado.tipo == "enlace" and enlace_equivalente(
            nombre, estado.destino, cambio.destino)
    if estado.tipo != "archivo" or estado.datos != cambio.datos:
        return False
    # Windows no conserva los bits POSIX: la comprobación exacta es del destino Linux.
    return os.name != "posix" or estado.modo == cambio.modo


def aplicar(raiz, plan, uuid, verificar, validar_resultado):
    """Aplica el plan con respaldo previo y reversión ante fallo."""
    exigir(not plan.bloqueos, "El plan tiene bloqueos y no se aplica.")
    verificar()
    exigir(all(leer_estado(raiz, nombre) == anterior
               for nombre, anterior in plan.anteriores.items()),
           "La configuración cambió después de preparar el plan.")
    respaldo = Path(tempfile.mkdtemp(prefix=".krn-013-respaldo-", dir=raiz))
    os.chmod(respaldo, 0o700)
    manifiesto = {
        "incidencia": INCIDENCIA,
        "version": 1,
        "fecha": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "uuid": uuid,
        "hostname": plan.hostname,
        "directorios_nuevos": [
            {"ruta": item.ruta, "modo": f"{item.modo:04o}",
             "uid": item.uid, "gid": item.gid} for item in plan.directorios
        ],
        "archivos": [],
    }
    for numero, (nombre, cambio) in enumerate(plan.cambios.items()):
        anterior = plan.anteriores[nombre]
        entrada = {"ruta": nombre}
        if isinstance(cambio, CambioEnlace):
            entrada.update(tipo="enlace", enlace_aplicado=cambio.destino,
                           existia=anterior.tipo != "ausente")
            if anterior.tipo == "enlace":
                entrada["enlace_anterior"] = anterior.destino
            elif anterior.tipo == "archivo":
                entrada.update(tipo_anterior="archivo",
                               sha256_anterior=hashlib.sha256(anterior.datos).hexdigest(),
                               modo_anterior=f"{anterior.modo:04o}")
        else:
            entrada.update(tipo="archivo", sha256_aplicado=hashlib.sha256(
                cambio.datos).hexdigest(), modo_aplicado=f"{cambio.modo:04o}",
                uid_aplicado=cambio.uid, gid_aplicado=cambio.gid,
                existia=anterior.tipo != "ausente")
            if anterior.tipo == "archivo":
                entrada.update(modo_anterior=f"{anterior.modo:04o}",
                               uid_anterior=anterior.uid, gid_anterior=anterior.gid,
                               sha256_anterior=hashlib.sha256(
                                   anterior.datos).hexdigest())
        if anterior.tipo == "archivo":
            copia = f"{numero:02d}.bak"
            escribir_archivo(respaldo / copia, CambioArchivo(anterior.datos, 0o600))
            entrada["copia"] = copia
        manifiesto["archivos"].append(entrada)
    escribir_archivo(respaldo / "manifiesto.json",
                     CambioArchivo(json.dumps(manifiesto, indent=2,
                                              ensure_ascii=False).encode("utf-8"), 0o600))
    sincronizar(respaldo)
    sincronizar(raiz)
    print(f"Respaldo: /{respaldo.name}/manifiesto.json", flush=True)
    intentados = []
    directorios_creados = []
    try:
        for directorio in plan.directorios:
            verificar()
            ruta = raiz.joinpath(*Path(directorio.ruta).parts)
            exigir(not ruta.exists() and not ruta.is_symlink(),
                   f"/{directorio.ruta} apareció durante la aplicación.")
            crear_directorio(ruta, directorio)
            directorios_creados.append(ruta)
        for nombre, cambio in plan.cambios.items():
            verificar()
            exigir(leer_estado(raiz, nombre) == plan.anteriores[nombre],
                   f"/{nombre} cambió durante la aplicación.")
            intentados.append(nombre)
            ruta = ruta_gestionada(raiz, nombre)
            if isinstance(cambio, CambioEnlace):
                crear_enlace(ruta, cambio.destino)
            else:
                escribir_archivo(ruta, cambio)
        verificar()
        for nombre, cambio in plan.cambios.items():
            exigir(igual_a_aplicado(nombre, leer_estado(raiz, nombre), cambio),
                   f"La verificación de /{nombre} falló.")
        validar_resultado()
    except (Exception, KeyboardInterrupt) as error:
        try:
            verificar()
            for nombre in reversed(intentados):
                verificar()
                actual = leer_estado(raiz, nombre)
                anterior = plan.anteriores[nombre]
                if actual == anterior:
                    continue
                exigir(igual_a_aplicado(nombre, actual, plan.cambios[nombre]),
                       f"/{nombre} cambió durante la reversión.")
                ruta = ruta_gestionada(raiz, nombre)
                if anterior.tipo == "ausente":
                    ruta.unlink()
                    sincronizar(ruta.parent)
                elif anterior.tipo == "archivo":
                    escribir_archivo(ruta, CambioArchivo(
                        anterior.datos, anterior.modo, anterior.uid, anterior.gid))
                elif anterior.tipo == "enlace":
                    crear_enlace(ruta, anterior.destino)
            for ruta in reversed(directorios_creados):
                if ruta.exists() and not any(ruta.iterdir()):
                    ruta.rmdir()
                    sincronizar(ruta.parent)
        except (Exception, KeyboardInterrupt) as fallo:
            raise Bloqueo(
                f"Aplicación fallida y reversión incompleta: {fallo}. "
                f"Usar /{respaldo.name}.") from error
        raise Bloqueo(
            f"Aplicación interrumpida; cambios revertidos. "
            f"Respaldo: /{respaldo.name}.") from error
    return respaldo


def consultar(*orden):
    resultado = subprocess.run(
        orden, capture_output=True, text=True, timeout=30,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
    exigir(resultado.returncode == 0,
           f"Falló la consulta de solo lectura: {orden[0]} (código {resultado.returncode}).")
    return resultado.stdout


def identidad(raiz, dispositivo, uuid, modo):
    exigir(os.name == "posix", "La verificación de montaje requiere Linux.")
    exigir(raiz != Path("/") and raiz.is_dir(), "La raíz debe ser distinta de /.")
    exigir(Path("/dev") in dispositivo.parents, "El dispositivo debe resolver dentro de /dev.")
    estado = dispositivo.stat()
    exigir(stat.S_ISBLK(estado.st_mode), "El dispositivo indicado no es de bloques.")
    exigir(estado.st_rdev != Path("/").stat().st_dev,
           "El dispositivo pertenece a la raíz anfitriona.")
    datos = consultar("findmnt", "--json", "--submounts", "--mountpoint", str(raiz),
                      "-o", "TARGET,FSTYPE,FSROOT,MAJ:MIN,VFS-OPTIONS,FS-OPTIONS,ID")
    montajes = json.loads(datos)["filesystems"]
    exigir(len(montajes) == 1 and not montajes[0].get("children"),
           "Se requiere exactamente un montaje y ningún submontaje.")
    montaje = montajes[0]
    numero = f"{os.major(estado.st_rdev)}:{os.minor(estado.st_rdev)}"
    exigir(montaje["target"] == str(raiz) and montaje["fsroot"] == "/"
           and montaje["fstype"] == "ext4" and montaje["maj:min"] == numero
           and raiz.stat().st_dev == estado.st_rdev,
           "El montaje no corresponde a la raíz ext4 completa del dispositivo indicado.")
    opciones = montaje["vfs-options"].split(",")
    opciones_fs = set(montaje["fs-options"].split(","))
    sin_recuperacion = bool(opciones_fs & {"noload", "norecovery"})
    exigir(modo in opciones and modo in opciones_fs, f"Se requiere un montaje en modo {modo}.")
    exigir(sin_recuperacion == (modo == "ro"),
           "Usa ro,noload para inspeccionar y rw con recuperación normal para aplicar.")
    vistas = consultar("findmnt", "--list", "--noheadings", "-o", "MAJ:MIN").split()
    exigir(vistas.count(numero) == 1, "El dispositivo también está montado en otra ruta.")
    campos = dict(linea.split("=", 1) for linea in
                  consultar("blkid", "-p", "-o", "export", "--", str(dispositivo)).splitlines()
                  if "=" in linea)
    exigir(campos.get("UUID", "").lower() == uuid and campos.get("TYPE") == "ext4",
           "El UUID o tipo del superblock no coincide.")
    inventario = consultar("lsblk", "--noheadings", "--raw", "-o", "MAJ:MIN,UUID")
    coincidencias = set()
    for linea in inventario.splitlines():
        campos_lsblk = linea.split()
        if len(campos_lsblk) == 2 and campos_lsblk[1].lower() == uuid:
            coincidencias.add(campos_lsblk[0])
    exigir(coincidencias == {numero}, "El UUID no es único y verificable en el inventario visible.")
    return estado.st_rdev, estado.st_ino, montaje["id"]


@contextmanager
def bloqueo_exclusivo(raiz):
    if os.name != "posix":
        yield None
        return
    import fcntl
    descriptor = os.open(raiz, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Bloqueo("Otra ejecución del configurador mantiene el bloqueo.") from None
        yield descriptor
    finally:
        os.close(descriptor)


def interrumpir(_senal, _marco):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--dry-run", action="store_true",
                       help="Inspecciona y muestra el plan sin escribir.")
    modos.add_argument("--apply", action="store_true",
                       help="Aplica el plan con respaldo y confirmación interactiva.")
    modos.add_argument("--diagnose", action="store_true",
                       help="Audita la raíz y el estado de red, DNS, tiempo y administración.")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--device", type=Path)
    parser.add_argument("--uuid", type=str.lower)
    parser.add_argument("--hostname")
    parser.add_argument("--interface", default="auto",
                        help="Nombre exacto de la interfaz o auto (Type=ether).")
    parser.add_argument("--dns", nargs="+", default=[])
    parser.add_argument("--fallback-dns", nargs="+", default=[])
    parser.add_argument("--search-domain", nargs="+", default=[])
    parser.add_argument("--ntp", nargs="+", default=list(NTP_POR_DEFECTO))
    parser.add_argument("--fallback-ntp", nargs="+", default=list(NTP_RESPALDO_POR_DEFECTO))
    parser.add_argument("--timezone", default="America/Tegucigalpa")
    parser.add_argument("--no-persistent-journal", action="store_true")
    parser.add_argument("--no-enable-services", action="store_true")
    args = parser.parse_args(argv)

    exigir(args.root.is_absolute(), "Indica una ruta absoluta para --root.")
    if args.uuid:
        exigir(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", args.uuid),
               "UUID inválido.")
    if (args.device is None) != (args.uuid is None):
        exigir(False, "Indica --device y --uuid juntos.")
    if args.device:
        exigir(args.device.is_absolute(), "Indica una ruta absoluta para --device.")
    exigir(not args.apply or (args.device and args.uuid),
           "La aplicación exige --device y --uuid.")
    exigir(os.name == "posix" and os.geteuid() == 0,
           "Ejecuta desde Ubuntu Live con sudo.")
    raiz = args.root.resolve(strict=True)
    modo = "ro" if args.dry_run or args.diagnose else "rw"
    inicial = None
    if args.device:
        dispositivo = args.device.resolve(strict=True)
        inicial = identidad(raiz, dispositivo, args.uuid, modo)

        def verificar():
            exigir(identidad(raiz, dispositivo, args.uuid, modo) == inicial,
                   "Cambió la identidad del montaje.")
    else:
        def verificar():
            exigir(raiz.is_dir() and not raiz.is_symlink(),
                   "La raíz dejó de ser un directorio directo.")

    opciones = Opciones(
        hostname=args.hostname,
        interfaz=args.interface,
        dns=tuple(dict.fromkeys(args.dns)),
        dns_respaldo=tuple(dict.fromkeys(args.fallback_dns)),
        dominios=tuple(dict.fromkeys(args.search_domain)),
        ntp=tuple(args.ntp),
        ntp_respaldo=tuple(args.fallback_ntp),
        zona=args.timezone,
        journal_persistente=not args.no_persistent_journal,
        habilitar_servicios=not args.no_enable_services,
        requiere_version=args.apply,
    )

    print(f"=== {INCIDENCIA} | {raiz} | {'simulación' if args.dry_run else 'diagnóstico' if args.diagnose else 'aplicación'} ===")
    if inicial is not None:
        print(f"Volumen ext4 validado: {args.device}, UUID {args.uuid}, {modo}.")
    plan = planificar(raiz, opciones)
    imprimir_plan(plan)
    if plan.bloqueos:
        return 2
    if args.diagnose:
        return 2 if (plan.cambios or plan.directorios) else 0
    if args.dry_run:
        return 0
    if not plan.cambios and not plan.directorios:
        print("No hay cambios que aplicar.")
        return 0

    exigir(sys.stdin.isatty(), "La confirmación exige una terminal interactiva.")
    if args.uuid:
        exigir(input("Escribe el UUID completo para aplicar: ").strip().lower() == args.uuid,
               "Confirmación del UUID incorrecta.")
    exigir(input(f"Escribe el hostname {plan.hostname} para aplicar: ").strip() == plan.hostname,
           "Confirmación del hostname incorrecta.")

    with bloqueo_exclusivo(raiz) as descriptor:
        if descriptor is not None:
            exigir((os.fstat(descriptor).st_dev, os.fstat(descriptor).st_ino) == inicial[:2],
                   "El descriptor no corresponde al montaje validado.")
            raiz_fijada = Path(f"/proc/self/fd/{descriptor}")
        else:
            raiz_fijada = raiz
        verificar()
        signal.signal(signal.SIGTERM, interrumpir)
        nuevo = planificar(raiz_fijada, opciones)
        exigir(not nuevo.bloqueos, "El plan cambió tras la confirmación.")
        exigir(nuevo.cambios == plan.cambios and nuevo.directorios == plan.directorios,
               "El estado de la raíz cambió tras la confirmación.")

        def validar_resultado():
            final = planificar(raiz_fijada, opciones)
            exigir(not final.bloqueos and not final.cambios and not final.directorios,
                   "El estado resultante difiere del plan; revisa los archivos y el respaldo.")

        aplicar(raiz_fijada, plan, args.uuid or "sin-uuid", verificar, validar_resultado)

    print("Configuración aplicada. Red, DNS y tiempo requieren validación tras el arranque.")
    print("Ejecuta scripts/krn-013/verificar-postarranque.sh dentro de Onyx.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bloqueo, OSError, subprocess.SubprocessError, ValueError, KeyError,
            KeyboardInterrupt) as error:
        print(f"[ERROR] {error or 'Operación interrumpida.'}", file=sys.stderr)
        sys.exit(1)
