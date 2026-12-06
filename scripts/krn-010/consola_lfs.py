"""Inspección offline de la consola sin ejecutar programas del destino."""

import os
import re
import shlex
import subprocess

from auditoria_lfs import RUTAS_UNIDADES, archivo_unidad, configuracion_unidad, unidad_valida


UNIDADES = (
    "default.target", "multi-user.target", "getty.target", "getty@.service",
    "getty@tty1.service", "systemd-user-sessions.service", "systemd-logind.service",
)
LIBS = ("/usr/lib", "/usr/lib64", "/lib", "/lib64", "/usr/lib/systemd")
SIN_SESION = {"false", "nologin"}


def ejecutable(ruta):
    return ruta.is_file() and bool(ruta.stat().st_mode & 0o111)


def estado_cuentas(raiz, resolver, passwd, shadow):
    for nombre, fila in passwd.items():
        protegida = shadow.get(nombre)
        if fila[1] == "x":
            marca = protegida[1] if protegida is not None else None
        else:
            marca = fila[1] if fila[1] in {"", "!", "!!", "*"} else None
        if marca is None:
            estado = "estado de contraseña indeterminado"
        elif marca.startswith(("!", "*")):
            estado = "contraseña bloqueada"
        elif not marca:
            estado = "sin contraseña configurada"
        else:
            estado = "credencial presente; acceso sin verificar"

        shell = fila[6] or "/bin/sh"
        ruta = resolver(raiz, shell) if shell.startswith("/") else None
        if ruta is not None and ruta.name not in SIN_SESION and ejecutable(ruta):
            hogar = fila[5].startswith("/") and resolver(raiz, fila[5]).is_dir()
            detalle = "shell ejecutable y hogar presente" if hogar else "shell ejecutable, hogar ausente o inválido"
        else:
            detalle = "shell no interactivo, inválido o ausente"
        yield f"{nombre}: {estado}; {detalle}."


def consultar_elf(*orden):
    return subprocess.run(orden, check=True, capture_output=True, text=True, timeout=30,
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}).stdout


def elf(raiz, resolver, consultar, ruta):
    """Proyecta intérprete y DT_NEEDED del ELF instalado, sin usar ldd."""
    if not ejecutable(ruta):
        return None, ["ejecutable ausente o sin permisos de ejecución"]
    try:
        salida = consultar("readelf", "-W", "-l", "-d", "-n", "--", str(ruta))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, ["metadatos ELF no disponibles; revisar con readelf del anfitrión"]
    bibliotecas = re.findall(r"\(NEEDED\)[^\n]*\[([^]\n]+)\]", salida)
    problemas = []
    for biblioteca in bibliotecas:
        if not re.fullmatch(r"[a-zA-Z0-9_.+-]+", biblioteca):
            problemas.append("dependencia ELF con búsqueda especial por verificar")
        elif not any(resolver(raiz, f"{base}/{biblioteca}").is_file() for base in LIBS):
            problemas.append(f"{biblioteca} no encontrada en las rutas base de LFS")
    interprete = re.search(r"Requesting program interpreter: (/[a-zA-Z0-9_./+-]+)\]", salida)
    if interprete and not ejecutable(resolver(raiz, interprete[1])):
        problemas.append("intérprete ELF del destino ausente o sin permisos")
    if "(RPATH)" in salida or "(RUNPATH)" in salida:
        problemas.append("ruta de búsqueda ELF personalizada por verificar")
    compilacion = re.search(r"Build ID:\s*([0-9a-fA-F]{8,128})\b", salida)
    if compilacion:
        problemas.append(f"Build ID {compilacion[1]} para cotejo con el registro de compilación")
    return bibliotecas, problemas


def diagnosticar(raiz, resolver, consultar):
    efectivos = {}
    for nombre in UNIDADES:
        archivo, valores = configuracion_unidad(raiz, resolver, nombre)
        efectivos[nombre] = valores
        if valores is None:
            yield f"{nombre}: " + ("ausente." if archivo is None else "enmascarada, inválida o con drop-in no resoluble.")
            continue
        sufijo = "resuelve mediante plantilla; activación por verificar." if nombre == "getty@tty1.service" \
            and archivo.name == "getty@.service" else "archivo disponible."
        yield f"{nombre}: {sufijo}"
        for campo in ("Requires", "Requisite", "BindsTo", "Wants", "After", "Before"):
            for dependencia in valores.get(campo, "").split():
                dependencia = dependencia.replace("%i", "tty1") if nombre == "getty@tty1.service" else dependencia
                if not re.fullmatch(r"[a-zA-Z0-9_.@:-]+\.[a-z]+", dependencia):
                    if "%" in dependencia:
                        yield f"{nombre}: {campo} contiene un especificador pendiente de resolución."
                    continue
                destino, _ = configuracion_unidad(raiz, resolver, dependencia)
                estado = "disponible" if unidad_valida(raiz, destino) else "sin archivo persistente verificable"
                yield f"{nombre}: {campo} {dependencia} ({estado})."

    enlaces = sum(os.path.lexists(resolver(raiz, f"{base}/getty.target.{tipo}") / "getty@tty1.service")
                  for base in RUTAS_UNIDADES for tipo in ("wants", "requires"))
    yield f"getty@tty1.service: {enlaces} entradas persistentes en getty.target.wants/requires."
    configuracion = next((f"{base}/systemd-nologin.conf"
                          for base in ("/etc/tmpfiles.d", "/run/tmpfiles.d", "/usr/local/lib/tmpfiles.d",
                                       "/usr/lib/tmpfiles.d")
                          if os.path.lexists(resolver(raiz, base) / "systemd-nologin.conf")), None)
    if configuracion:
        ruta = resolver(raiz, configuracion)
        estado = "enmascarada" if ruta == raiz / "dev/null" else "presente" if ruta.is_file() else "no resoluble"
        yield f"systemd-nologin.conf: {estado} en {configuracion}."
    else:
        yield "systemd-nologin.conf: ausente."
    for nombre in ("/etc/nologin", "/run/nologin", "/etc/login.defs", "/etc/securetty",
                   "/etc/pam.d", "/etc/pam.d/login", "/etc/pam.d/other", "/etc/pam.conf",
                   "/usr/lib/pam.d/login", "/usr/lib/pam.d/other"):
        ruta = resolver(raiz, nombre)
        yield f"{nombre}: {'presente' if ruta.exists() else 'ausente'}."
    yield "/run en un montaje offline puede diferir del tmpfs del arranque."
    cfg_login = resolver(raiz, "/etc/login.defs")
    if cfg_login.is_file():
        for ruta in re.findall(r"(?m)^\s*NOLOGINS_FILE[ \t]+(/[a-zA-Z0-9_./-]+)", cfg_login.read_text(
                encoding="utf-8", errors="replace")):
            yield f"NOLOGINS_FILE {ruta}: {'presente' if resolver(raiz, ruta).exists() else 'ausente'}."

    modulos = {archivo.name for base in LIBS
               if (directorio := resolver(raiz, f"{base}/security")).is_dir()
               for archivo in directorio.glob("pam_*.so")
               if re.fullmatch(r"pam_[a-zA-Z0-9_]+\.so", archivo.name)
               and resolver(raiz, f"{base}/security/{archivo.name}").is_file()}
    yield "Módulos PAM: " + (", ".join(sorted(modulos)) if modulos else "ninguno en rutas base") + "."
    for nombre in ("/usr/lib/pkgconfig/systemd.pc", "/usr/share/pkgconfig/systemd.pc"):
        metadata = resolver(raiz, nombre)
        if metadata.is_file():
            version = re.search(r"(?m)^Version:[ \t]*([0-9][0-9.a-z-]*)\s*$",
                                metadata.read_text(encoding="utf-8", errors="replace"))
            if version:
                yield f"{nombre}: systemd {version[1]}; cotejar con el registro de compilación."
            break

    getty = (efectivos["getty@tty1.service"] or {}).get("ExecStart", "")
    login = "/bin/login"
    getty_ruta = next((ruta for ruta in ("/sbin/agetty", "/usr/sbin/agetty", "/usr/bin/agetty")
                       if ejecutable(resolver(raiz, ruta))), "/sbin/agetty")
    try:
        argumentos = shlex.split(getty)
    except ValueError:
        argumentos = []
    if argumentos:
        programa = argumentos[0].lstrip("-@:+!|")
        if programa.startswith("/") and programa.rsplit("/", 1)[-1] == "agetty":
            getty_ruta = programa
        else:
            yield "getty@tty1.service: ExecStart no coincide con agetty; revisar el comando real."
        if any(arg in {"-a", "--autologin", "-o", "--login-options"}
               or arg.startswith(("--autologin=", "--login-options=")) for arg in argumentos[1:]):
            yield "Getty tiene opciones de login o autologin; revisar el comando efectivo sin publicar sus argumentos."
        for indice, arg in enumerate(argumentos[1:], 1):
            if arg in {"-l", "--login-program"}:
                login = argumentos[indice + 1] if indice + 1 < len(argumentos) else ""
                break
            if arg.startswith("--login-program="):
                login = arg.partition("=")[2]
                break
    else:
        yield "getty@tty1.service: ExecStart persistente no interpretable o ausente."

    for etiqueta, ruta in (("systemd", "/usr/lib/systemd/systemd"),
                           ("agetty", getty_ruta), ("login", login), ("bash", "/bin/bash")):
        if not re.fullmatch(r"/[a-zA-Z0-9_./+-]+", ruta):
            yield f"{etiqueta}: ruta efectiva por verificar."
            continue
        bibliotecas, problemas = elf(raiz, resolver, consultar, resolver(raiz, ruta))
        for problema in problemas:
            yield f"{etiqueta}: {problema}."
        if bibliotecas is None:
            continue
        yield f"{etiqueta}: ELF inspeccionado, {len(bibliotecas)} dependencias directas."
        if etiqueta == "login":
            if any(lib.startswith("libpam.so") for lib in bibliotecas):
                yield "login enlaza con libpam; verificar módulos y pila efectiva de login."
            else:
                yield "login sin enlace directo a libpam; cotejar compilación de Shadow y dependencias transitivas."
