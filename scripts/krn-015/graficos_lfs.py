"""Preparación offline de DRM/KMS, Mesa, entrada y dispositivos gráficos para LFS 13.1-systemd."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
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


INCIDENCIA = "KRN-015"
REGLAS_UDEV = "etc/udev/rules.d/70-onyx-graficos.rules"
MODULOS = "etc/modules-load.d/onyx-graficos.conf"

CONFIG_OBLIGATORIA = {
    "CONFIG_DRM": "DRM/KMS",
    "CONFIG_DRM_KMS_HELPER": "ayudante KMS",
    "CONFIG_INPUT": "subsistema de entrada",
    "CONFIG_INPUT_EVDEV": "eventos evdev",
}
CONFIG_VIDEO_RECOMENDADA = {
    "CONFIG_DRM_FBDEV_EMULATION": "emulación fbdev",
    "CONFIG_FRAMEBUFFER_CONSOLE": "consola framebuffer",
}
CONFIG_ENTRADA_RECOMENDADA = {
    "CONFIG_INPUT_KEYBOARD": "teclados",
    "CONFIG_INPUT_MOUSE": "ratones",
    "CONFIG_HID": "HID",
    "CONFIG_USB_HID": "HID USB",
}
CONTROLADORES_DRM = {
    "CONFIG_DRM_I915": "i915",
    "CONFIG_DRM_AMDGPU": "amdgpu",
    "CONFIG_DRM_RADEON": "radeon",
    "CONFIG_DRM_NOUVEAU": "nouveau",
    "CONFIG_DRM_VIRTIO_GPU": "virtio_gpu",
    "CONFIG_DRM_VMWGFX": "vmwgfx",
    "CONFIG_DRM_QXL": "qxl",
    "CONFIG_DRM_AST": "ast",
    "CONFIG_DRM_MGAG200": "mgag200",
    "CONFIG_DRM_BOCHS": "bochs",
    "CONFIG_DRM_CIRRUS": "cirrus",
    "CONFIG_DRM_SIMPLEDRM": "simpledrm",
}
CONTROLADORES_FISICOS = {"CONFIG_DRM_I915", "CONFIG_DRM_AMDGPU",
                         "CONFIG_DRM_RADEON", "CONFIG_DRM_NOUVEAU"}
CONTROLADORES_VIRTUALES = {"CONFIG_DRM_VIRTIO_GPU", "CONFIG_DRM_VMWGFX",
                           "CONFIG_DRM_QXL", "CONFIG_DRM_AST",
                           "CONFIG_DRM_MGAG200", "CONFIG_DRM_BOCHS",
                           "CONFIG_DRM_CIRRUS", "CONFIG_DRM_SIMPLEDRM"}
MODULOS_ENTRADA = {
    "CONFIG_INPUT_EVDEV": "evdev",
    "CONFIG_INPUT_UINPUT": "uinput",
    "CONFIG_HID_GENERIC": "hid_generic",
    "CONFIG_USB_HID": "usbhid",
}

LIBRERIAS_MESA_OBLIGATORIAS = {
    "libdrm.so.2": "libdrm",
    "libEGL.so.1": "Mesa EGL",
    "libGLESv2.so.2": "Mesa GLES",
    "libgbm.so.1": "Mesa GBM",
    "libinput.so.10": "libinput",
    "libevdev.so.2": "libevdev",
}
LIBRERIAS_MESA_RECOMENDADAS = {
    "libGL.so.1": "Mesa GLX",
    "libglapi.so.0": "Mesa glapi",
    "libvulkan.so.1": "cargador Vulkan",
}
BASES_LIBRERIAS = ("usr/lib", "usr/lib64", "lib", "lib64")
BASES_PKGCONFIG = ("usr/lib/pkgconfig", "usr/lib64/pkgconfig", "usr/share/pkgconfig")
REGLAS_BASE_SYSTEMD = {"50-udev-default.rules", "60-persistent-input.rules",
                       "70-uaccess.rules", "71-seat.rules", "73-seat-late.rules",
                       "80-drivers.rules", "99-systemd.rules"}

UNIDADES_GRAFICOS = ("systemd-udevd.service", "systemd-logind.service")
BINARIOS_SYSTEMD = ("systemd-udevd", "systemd-logind")
HERRAMIENTAS = ("udevadm", "loginctl")
GRUPOS_ENTRADA = ("video", "input")
GRUPO_RENDER = "render"


class Bloqueo(Exception):
    """Hallazgo que impide aplicar el plan."""


def exigir(condicion, mensaje):
    if not condicion:
        raise Bloqueo(mensaje)


@dataclass(frozen=True)
class Opciones:
    usuario: Optional[str] = None
    config_kernel: Optional[str] = None
    requiere_version: bool = True
    requiere_mesa: bool = True
    cargar_modulos: bool = True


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
    kernel: str = ""
    modulos: List[str] = field(default_factory=list)
    mesa: Dict[str, str] = field(default_factory=dict)
    grupos: Dict[str, int] = field(default_factory=dict)
    cuentas: Dict[str, Tuple[int, int]] = field(default_factory=dict)
    controladores: List[str] = field(default_factory=list)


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
                   "Se asume una raíz LFS 13.1; revisa la identidad de la copia.")
        if opciones.requiere_version:
            exigir(False, mensaje)
        plan.mensajes.append(mensaje)


def validar_entorno(raiz, _opciones, plan):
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
    exigir((raiz / "etc/passwd").is_file(), "Falta /etc/passwd en la raíz.")
    exigir((raiz / "etc/group").is_file(), "Falta /etc/group en la raíz.")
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
    plan.hostname = hostname
    plan.info.append(f"Hostname verificado: {hostname}.")


def _leer_config_explicita(ruta):
    exigir(Path(ruta).is_absolute(), "Indica una ruta absoluta para --kernel-config.")
    archivo = Path(ruta)
    exigir(archivo.is_file(), f"No existe el archivo de configuración del kernel: {ruta}.")
    try:
        return archivo.read_text(encoding="utf-8", errors="replace"), str(archivo)
    except OSError as error:
        raise Bloqueo(f"No se pudo leer {ruta}: {error}") from None


def _candidatos_config(raiz):
    boot = raiz / "boot"
    candidatos = []
    if boot.is_dir() and not boot.is_symlink():
        candidatos.extend(sorted(boot.glob("config-*")))
    for modulo in sorted((raiz / "usr/lib/modules").glob("*/config")):
        candidatos.append(modulo)
    for modulo in sorted((raiz / "lib/modules").glob("*/config")):
        candidatos.append(modulo)
    return [ruta for ruta in candidatos
            if ruta.is_file() and not ruta.is_symlink()]


def leer_config_kernel(raiz, explicita, plan):
    if explicita:
        texto, origen = _leer_config_explicita(explicita)
    else:
        candidatos = _candidatos_config(raiz)
        exigir(candidatos,
               "No se encontró /boot/config-* ni /usr/lib/modules/*/config en la raíz. "
               "Usa --kernel-config con la configuración instalada en el destino.")
        archivo = candidatos[-1]
        texto = archivo.read_text(encoding="utf-8", errors="replace")
        origen = "/" + archivo.relative_to(raiz).as_posix()
    valores = {}
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia.startswith("# CONFIG_") and limpia.endswith(" is not set"):
            valores[limpia[2:].split(" ", 1)[0]] = "n"
        elif limpia.startswith("CONFIG_") and "=" in limpia:
            clave, valor = limpia.split("=", 1)
            valores[clave.strip()] = valor.strip().strip('"')
    exigir(valores, f"El archivo {origen} no contiene una configuración de kernel reconocible.")
    plan.kernel = origen
    return valores


def validar_kernel(raiz, opciones, plan):
    valores = leer_config_kernel(raiz, opciones.config_kernel, plan)
    faltan = [f"{simbolo} ({descripcion})" for simbolo, descripcion
              in CONFIG_OBLIGATORIA.items() if valores.get(simbolo) not in {"y", "m"}]
    exigir(not faltan,
           "El kernel no habilita DRM/KMS o entrada: " + ", ".join(faltan)
           + f". Revisa {plan.kernel} antes de aplicar.")
    controladores = [simbolo for simbolo in CONTROLADORES_DRM
                     if valores.get(simbolo) in {"y", "m"}]
    exigir(controladores,
           "El kernel no incluye ningún controlador DRM/KMS "
           f"(revisa {plan.kernel}).")
    plan.controladores = controladores
    plan.info.append(
        "Controladores DRM/KMS en el kernel: "
        + ", ".join(CONTROLADORES_DRM[s] for s in controladores) + ".")
    if not (set(controladores) & CONTROLADORES_FISICOS):
        plan.mensajes.append(
            "El kernel solo incluye controladores gráficos virtuales o genéricos. "
            "El contrato KDE espera i915, amdgpu o nouveau; si la copia arranca en "
            "hardware físico, recompila el kernel.")
    for simbolo, descripcion in CONFIG_VIDEO_RECOMENDADA.items():
        if valores.get(simbolo) not in {"y", "m"}:
            plan.mensajes.append(
                f"El kernel no habilita {descripcion} ({simbolo}); "
                "la consola o el primer cambio de modo pueden fallar.")
    for simbolo, descripcion in CONFIG_ENTRADA_RECOMENDADA.items():
        if valores.get(simbolo) not in {"y", "m"}:
            plan.mensajes.append(
                f"El kernel no habilita {descripcion} ({simbolo}); "
                "revisa teclado, ratón o dispositivos USB.")

    modulos = set()
    for simbolo, modulo in {**CONTROLADORES_DRM, **MODULOS_ENTRADA}.items():
        if valores.get(simbolo) == "m":
            modulos.add(modulo)
    plan.modulos = sorted(modulos)
    if plan.modulos:
        plan.info.append(
            "Módulos de gráficos o entrada que se cargarán al arranque: "
            + ", ".join(plan.modulos) + ".")


def buscar_libreria(raiz, nombre):
    encontradas = []
    for base in BASES_LIBRERIAS:
        ruta = raiz.joinpath(*Path(base).parts) / nombre
        if ruta.is_file():
            encontradas.append(f"{base}/{nombre}")
    return encontradas


def version_pkgconfig(raiz, nombres):
    for base in BASES_PKGCONFIG:
        for nombre in nombres:
            ruta = raiz.joinpath(*Path(base).parts) / nombre
            if not ruta.is_file():
                continue
            try:
                texto = ruta.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for linea in texto.splitlines():
                if linea.strip().startswith("Version:"):
                    return linea.split(":", 1)[1].strip(), f"{base}/{nombre}"
    return None, None


def validar_mesa(raiz, opciones, plan):
    faltan = [descripcion for nombre, descripcion
              in LIBRERIAS_MESA_OBLIGATORIAS.items()
              if not buscar_libreria(raiz, nombre)]
    if faltan:
        mensaje = ("Faltan bibliotecas de Mesa o entrada: " + ", ".join(faltan)
                   + ". Construye libdrm, libinput y Mesa con construir-mesa.sh.")
        if opciones.requiere_mesa:
            exigir(False, mensaje)
        plan.mensajes.append(mensaje)
    for nombre, descripcion in LIBRERIAS_MESA_RECOMENDADAS.items():
        if not buscar_libreria(raiz, nombre):
            plan.mensajes.append(
                f"Falta {descripcion} ({nombre}); algunas aplicaciones X11 o Vulkan "
                "pueden no iniciar.")
    drivers = sorted((raiz / "usr/lib/dri").glob("*_dri.so")) + \
        sorted((raiz / "usr/lib64/dri").glob("*_dri.so")) + \
        sorted((raiz / "lib/dri").glob("*_dri.so")) + \
        sorted((raiz / "lib64/dri").glob("*_dri.so"))
    if not drivers:
        plan.mensajes.append(
            "No se encontraron controladores DRI de Mesa en /usr/lib/dri; "
            "la aceleración 3D puede quedar en software o fallar.")
    version, origen = version_pkgconfig(raiz, ("gbm.pc", "egl.pc", "libEGL.pc",
                                                "libGL.pc", "gl.pc"))
    if version:
        plan.mesa["version"] = version
        plan.mesa["origen"] = origen
        plan.info.append(f"Mesa registrado: versión {version} en /{origen}.")
    else:
        plan.mensajes.append(
            "No se pudo determinar la versión de Mesa por pkg-config; "
            "revisa /usr/lib/pkgconfig o la instalación de BLFS.")
    if drivers:
        plan.info.append(
            f"Controladores DRI presentes: {len(drivers)} archivo(s).")


def _lineas_regla(texto):
    for linea in texto.splitlines():
        limpia = linea.split("#", 1)[0].strip()
        if limpia:
            yield limpia


def _regla_afecta_graficos(linea):
    subsistema = re.search(r'SUBSYSTEM=="(drm|input)"', linea)
    kernel = re.search(r'KERNEL=="(card|renderD|event|mouse|js|input)[^"]*"', linea)
    if not subsistema and not kernel:
        return False
    return any(token in linea for token in ('TAG+="uaccess"', "GROUP=", "MODE="))


def validar_conflictos_udev(raiz, _opciones, plan):
    nuestro = Path(REGLAS_UDEV).name
    for base in ("etc/udev/rules.d", "run/udev/rules.d", "usr/lib/udev/rules.d"):
        directorio = raiz.joinpath(*Path(base).parts)
        if not directorio.is_dir() or directorio.is_symlink():
            continue
        for ruta in sorted(directorio.glob("*.rules")):
            relativa = f"{base}/{ruta.name}"
            if relativa == REGLAS_UDEV or ruta.is_symlink() or not ruta.is_file():
                continue
            try:
                texto = ruta.read_text(encoding="utf-8", errors="replace")
            except OSError:
                plan.mensajes.append(f"/{relativa} no se pudo leer; revisar a mano.")
                continue
            if not any(_regla_afecta_graficos(linea) for linea in _lineas_regla(texto)):
                continue
            if ruta.name in REGLAS_BASE_SYSTEMD:
                plan.info.append(
                    f"Regla base de systemd detectada: /{relativa}.")
                continue
            if ruta.name > nuestro:
                exigir(False,
                       f"/{relativa} se aplica después de /{REGLAS_UDEV} y también "
                       "configura acceso a DRM o entrada; podría sobrescribirlo.")
            plan.mensajes.append(
                f"/{relativa} configura acceso a DRM o entrada antes de "
                f"/{REGLAS_UDEV}; nuestra regla tiene prioridad.")
    uaccess = raiz / "usr/lib/udev/rules.d/70-uaccess.rules"
    asiento = raiz / "usr/lib/udev/rules.d/73-seat-late.rules"
    if uaccess.is_file():
        plan.info.append("Reglas uaccess de systemd presentes: /usr/lib/udev/rules.d/70-uaccess.rules.")
    else:
        plan.mensajes.append(
            "Falta /usr/lib/udev/rules.d/70-uaccess.rules; la regla de KRN-015 "
            "marca uaccess, pero el builtin de systemd debe aplicarlo.")
    if asiento.is_file():
        plan.info.append("Reglas de asiento de systemd presentes: /usr/lib/udev/rules.d/73-seat-late.rules.")
    else:
        plan.mensajes.append(
            "Falta /usr/lib/udev/rules.d/73-seat-late.rules; uaccess no se "
            "aplicará a los dispositivos del asiento.")


def validar_cuentas(raiz, opciones, plan):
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
        try:
            uid, gid = int(campos[2]), int(campos[3])
        except ValueError:
            raise Bloqueo(f"UID o GID inválido en /etc/passwd, línea {numero}.") from None
        cuentas[campos[0]] = (uid, gid)
    grupos = {}
    miembros = {}
    for numero, linea in enumerate(group.splitlines(), 1):
        if not linea or linea.startswith("#"):
            continue
        campos = linea.split(":")
        exigir(len(campos) == 4, f"Línea {numero} inválida en /etc/group.")
        try:
            grupos[campos[0]] = int(campos[2])
        except ValueError:
            raise Bloqueo(f"GID inválido en /etc/group, línea {numero}.") from None
        miembros[campos[0]] = {nombre for nombre in campos[3].split(",") if nombre}
    exigir("root" in cuentas and cuentas["root"][0] == 0,
           "/etc/passwd no define root con UID 0.")
    for nombre in GRUPOS_ENTRADA:
        exigir(nombre in grupos,
               f"Falta el grupo {nombre}; udev no podrá asignar permisos a "
               "las tarjetas gráficas o a los dispositivos de entrada.")
    if GRUPO_RENDER not in grupos:
        plan.mensajes.append(
            "El grupo render no existe (LFS 13.1 no lo crea en el capítulo 7.6). "
            "KRN-015 usa uaccess y no lo requiere; créalo solo si alguna "
            "herramienta headless lo necesita.")
    if opciones.usuario:
        exigir(opciones.usuario in cuentas,
               f"El usuario {opciones.usuario} no existe en /etc/passwd.")
        uid, gid = cuentas[opciones.usuario]
        for nombre in GRUPOS_ENTRADA:
            gid_grupo = grupos[nombre]
            if gid == gid_grupo or opciones.usuario in miembros.get(nombre, set()):
                plan.info.append(
                    f"El usuario {opciones.usuario} pertenece al grupo {nombre}.")
            else:
                plan.mensajes.append(
                    f"El usuario {opciones.usuario} no pertenece al grupo {nombre}; "
                    "uaccess cubre la sesión activa, pero el acceso fuera de ella "
                    "puede fallar.")
    plan.cuentas = cuentas
    plan.grupos = grupos
    plan.info.append("Grupos video e input presentes.")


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


def validar_servicios(raiz, _opciones, plan):
    for unidad in UNIDADES_GRAFICOS:
        relativa, _ruta = buscar_unidad(raiz, unidad)
        exigir(relativa is not None, f"Falta la unidad {unidad}.")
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
    for herramienta in HERRAMIENTAS:
        encontrada = None
        for base in ("usr/bin", "bin"):
            ruta = raiz.joinpath(*Path(base).parts) / herramienta
            if ruta.is_file():
                encontrada = f"{base}/{herramienta}"
                break
        if encontrada is None:
            plan.mensajes.append(
                f"Falta /usr/bin/{herramienta}; la verificación postarranque "
                "puede quedar incompleta.")
        else:
            plan.info.append(f"Herramienta presente: /{encontrada}.")


def contenido_udev():
    return (
        "# KRN-015 - ONYX OS\n"
        "# Acceso del asiento activo a tarjetas DRM/KMS y dispositivos de entrada.\n"
        "# Complementa 50-udev-default.rules, 70-uaccess.rules y 73-seat-late.rules.\n"
        "# Archivo administrado por KRN-015. No editar a mano.\n"
        'SUBSYSTEM=="drm", KERNEL=="card[0-9]*", TAG+="uaccess"\n'
        'SUBSYSTEM=="drm", KERNEL=="renderD[0-9]*", TAG+="uaccess"\n'
        'SUBSYSTEM=="input", KERNEL=="event[0-9]*", TAG+="uaccess"\n'
        'SUBSYSTEM=="input", KERNEL=="mouse[0-9]*", TAG+="uaccess"\n'
    )


def contenido_modulos(modulos):
    lineas = [
        "# KRN-015 - ONYX OS",
        "# Módulos DRM/KMS y de entrada que el kernel construyó como módulos.",
        "# Se cargan al arranque antes de que systemd-udevd atienda el hardware.",
        "# Archivo administrado por KRN-015. No editar a mano.",
    ]
    lineas.extend(sorted(set(modulos)))
    return "\n".join(lineas) + "\n"


def planificar_graficos(raiz, opciones, plan):
    agregar_directorio(plan, raiz, "etc/udev/rules.d")
    agregar_archivo(plan, raiz, REGLAS_UDEV, contenido_udev(), 0o644)
    if opciones.cargar_modulos and plan.modulos:
        agregar_directorio(plan, raiz, "etc/modules-load.d")
        agregar_archivo(plan, raiz, MODULOS,
                        contenido_modulos(plan.modulos), 0o644)
        plan.info.append(
            f"/{MODULOS} cargará {len(plan.modulos)} módulo(s) al arranque.")
    elif plan.modulos:
        plan.mensajes.append(
            "Hay módulos de gráficos o entrada, pero --no-modules-load "
            "desactiva su carga automática.")
    else:
        plan.info.append(
            "El kernel integra los controladores como parte de la imagen; "
            "no se necesita modules-load para gráficos.")


def validar_opciones(opciones):
    if opciones.usuario is not None:
        exigir(re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]{0,31}", opciones.usuario),
               f"Nombre de usuario inválido: {opciones.usuario}.")
    if opciones.config_kernel is not None:
        exigir(Path(opciones.config_kernel).is_absolute(),
               "Indica una ruta absoluta para --kernel-config.")


def planificar(raiz, opciones):
    plan = Plan()
    validar_opciones(opciones)
    for validacion in (validar_version, validar_entorno, validar_kernel,
                       validar_mesa, validar_conflictos_udev,
                       validar_cuentas, validar_servicios):
        try:
            validacion(raiz, opciones, plan)
        except (Bloqueo, OSError) as error:
            plan.bloqueos.append(str(error))
    if plan.bloqueos:
        return plan
    try:
        planificar_graficos(raiz, opciones, plan)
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
    fd, temporal = tempfile.mkstemp(prefix=".krn-015-", dir=ruta.parent)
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
    temporal = ruta.parent / f".krn-015-enlace-{os.getpid()}-{time.time_ns()}"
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
        return (estado.tipo == "enlace"
                and estado.destino == cambio.destino)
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
    respaldo = Path(tempfile.mkdtemp(prefix=".krn-015-respaldo-", dir=raiz))
    os.chmod(respaldo, 0o700)
    manifiesto = {
        "incidencia": INCIDENCIA,
        "version": 1,
        "fecha": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "uuid": uuid,
        "hostname": plan.hostname,
        "kernel": plan.kernel,
        "mesa": plan.mesa,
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
                       help="Audita kernel, Mesa, entrada y reglas de dispositivos.")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--device", type=Path)
    parser.add_argument("--uuid", type=str.lower)
    parser.add_argument("--kernel-config",
                        help="Configuración del kernel (por defecto /boot/config-* de la raíz).")
    parser.add_argument("--usuario",
                        help="Cuenta local que debe poder usar la sesión gráfica.")
    parser.add_argument("--allow-missing-mesa", action="store_true",
                        help="Permite aplicar solo las reglas aunque falte Mesa.")
    parser.add_argument("--no-modules-load", action="store_true",
                        help="No crea /etc/modules-load.d/onyx-graficos.conf.")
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
        usuario=args.usuario,
        config_kernel=args.kernel_config,
        requiere_version=args.apply,
        requiere_mesa=args.apply and not args.allow_missing_mesa,
        cargar_modulos=not args.no_modules_load,
    )

    print(f"=== {INCIDENCIA} | {raiz} | "
          f"{'simulación' if args.dry_run else 'diagnóstico' if args.diagnose else 'aplicación'} ===")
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

    print("Configuración aplicada. DRM/KMS, Mesa y entrada requieren validación tras el arranque.")
    print("Ejecuta KRN-015/verificar-postarranque.sh dentro de Onyx.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bloqueo, OSError, subprocess.SubprocessError, ValueError, KeyError,
            KeyboardInterrupt) as error:
        print(f"[ERROR] {error or 'Operación interrumpida.'}", file=sys.stderr)
        sys.exit(1)
