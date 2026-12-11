"""Preparación offline de LFS 13.1-systemd."""

import argparse
from collections import deque
from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auditoria_lfs as auditoria
import consola_lfs as consola


LOCALE = "es_HN.UTF-8"
BASES_CUENTAS = ("etc/passwd", "etc/group", "etc/shadow", "etc/gshadow")
NSS = """passwd: files systemd
group: files systemd
shadow: files systemd
hosts: mymachines resolve [!UNAVAIL=return] files myhostname dns
networks: files
protocols: files
services: files
ethers: files
rpc: files
"""


class Bloqueo(Exception):
    pass


def exigir(condicion, mensaje):
    if not condicion:
        raise Bloqueo(mensaje)


def consultar(*orden):
    resultado = subprocess.run(orden, capture_output=True, text=True, timeout=30,
                               env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
    if orden[0] == "lsblk" and resultado.returncode != 0:
        # Mostrar solo diagnósticos conocidos; stderr puede incluir rutas y datos del equipo.
        detalle = "lsblk no emitió un diagnóstico."
        for linea in resultado.stderr.splitlines():
            if re.fullmatch(
                r"lsblk: (?:mutually exclusive arguments: (?:--(?:list|raw|noheadings|output)[ ,]*)+"
                r"|unknown column: (?:MAJ:MIN|UUID|MAJ:MIN,UUID))",
                linea,
            ):
                detalle = linea
                break
            causa = linea.rsplit(": ", 1)[-1]
            if causa in {"Permission denied", "Operation not permitted", "No such file or directory",
                         "Input/output error"}:
                detalle = causa
                break
            if linea.strip():
                detalle = "Diagnóstico adicional omitido para proteger los datos del equipo."
        raise Bloqueo(f"Falló la consulta de solo lectura: lsblk (código {resultado.returncode}). {detalle}")
    exigir(resultado.returncode == 0, f"Falló la consulta de solo lectura: {orden[0]}.")
    return resultado.stdout


def identidad(raiz, dispositivo, uuid, modo, *, exigir_acl=False):
    """Comprueba el montaje exacto, el superblock y los dispositivos visibles."""
    exigir(raiz != Path("/") and raiz.is_dir(), "La raíz debe ser un directorio distinto de /.")
    exigir(Path("/dev") in dispositivo.parents, "El dispositivo debe resolver dentro de /dev.")
    estado = dispositivo.stat()
    exigir(stat.S_ISBLK(estado.st_mode), "El dispositivo indicado no es de bloques.")
    exigir(estado.st_rdev != Path("/").stat().st_dev, "El dispositivo pertenece a la raíz anfitriona.")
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
    exigir(not exigir_acl or "noacl" not in opciones_fs, "La migracion exige ACL habilitadas.")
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
    coincidencias = {fila[0] for linea in inventario.splitlines() if (fila := linea.split())
                     and len(fila) == 2 and fila[1].lower() == uuid}
    exigir(coincidencias == {numero}, "El UUID no es único y verificable en el inventario visible.")
    estado_raiz = raiz.stat()
    exigir(estado_raiz.st_uid == 0 and not estado_raiz.st_mode & 0o022,
           "La raíz LFS debe pertenecer a root y estar protegida contra escrituras de grupo y terceros.")
    return estado.st_rdev, estado_raiz.st_ino, montaje["id"]


def ruta_simple(raiz, relativa):
    """Ruta administrada: cada padre existe, está en el volumen y no es un enlace."""
    partes = Path(relativa).parts
    exigir(partes and not Path(relativa).is_absolute() and ".." not in partes,
           "Ruta administrada inválida.")
    actual = raiz
    for parte in partes[:-1]:
        actual /= parte
        estado = actual.lstat()
        exigir(stat.S_ISDIR(estado.st_mode) and estado.st_dev == raiz.stat().st_dev,
               f"Directorio no válido dentro de LFS: {relativa}.")
        if os.name == "posix":
            exigir(estado.st_uid == 0 and not estado.st_mode & 0o022,
                   f"Directorio administrado sin protección de root: {relativa}.")
    return actual / partes[-1]


def resolver_lfs(raiz, relativa):
    """Resuelve solo para inspección, con enlaces absolutos relativos a LFS."""
    pendientes = deque(relativa.split("/"))
    partes = []
    saltos = 0
    while pendientes:
        parte = pendientes.popleft()
        if parte in {"", "."}:
            continue
        if parte == "..":
            if partes:
                partes.pop()
            continue
        candidato = raiz.joinpath(*partes, parte)
        if candidato.is_symlink():
            saltos += 1
            exigir(saltos <= 40, f"Bucle de enlaces en {relativa}.")
            enlace = os.readlink(candidato)
            if enlace.startswith("/"):
                partes.clear()
            pendientes.extendleft(reversed(enlace.split("/")))
        else:
            partes.append(parte)
    return raiz.joinpath(*partes)


@dataclass(frozen=True)
class Archivo:
    datos: bytes
    modo: int
    uid: int = 0
    gid: int = 0


def leer(raiz, nombre):
    ruta = ruta_simple(raiz, nombre)
    try:
        estado = ruta.lstat()
    except FileNotFoundError:
        return None
    exigir(stat.S_ISREG(estado.st_mode) and estado.st_nlink == 1
           and estado.st_dev == raiz.stat().st_dev, f"Archivo no regular o con enlaces: /{nombre}.")
    modo = stat.S_IMODE(estado.st_mode)
    if os.name == "posix":
        exigir(estado.st_uid == 0 and not modo & 0o7022, f"Propietario o modo inseguro: /{nombre}.")
        exigir(not os.listxattr(ruta), f"/{nombre} tiene atributos extendidos que requieren revisión.")
    if nombre in {"etc/shadow", "etc/gshadow"} and os.name == "posix":
        exigir(modo in {0, 0o400, 0o600, 0o640} and (modo != 0o640 or estado.st_gid == 0),
               f"Permisos o grupo de /{nombre} requieren revisión.")
    return Archivo(ruta.read_bytes(), modo, estado.st_uid, estado.st_gid)


def texto(archivo, nombre):
    try:
        datos = archivo.datos.decode("utf-8") if archivo else ""
    except UnicodeError:
        raise Bloqueo(f"/{nombre} no está codificado en UTF-8.") from None
    exigir(not any(ord(c) < 32 and c not in "\n\t" for c in datos),
           f"Caracteres de control en /{nombre}.")
    return datos


def tabla(archivo, nombre, campos):
    filas = {}
    for linea in texto(archivo, nombre).splitlines():
        fila = linea.split(":")
        exigir(len(fila) == campos and re.fullmatch(r"[a-zA-Z0-9_.-]+\$?", fila[0])
               and fila[0] not in filas,
               f"Campos o nombres duplicados en /{nombre}.")
        filas[fila[0]] = fila
    return filas


def ids(filas, indice):
    valores = [fila[indice] for fila in filas.values()]
    exigir(all(re.fullmatch(r"[0-9]{1,10}", v) and int(v) < 2**32 - 1 for v in valores),
           "UID o GID inválido.")
    numeros = set(map(int, valores))
    exigir(len(numeros) == len(valores), "UID o GID duplicado.")
    return numeros


def estado_credencial(valor, es_grupo):
    """Clasifica el campo protegido sin exponer ni interpretar su contenido."""
    if valor == "x":
        return "marcador x"
    if not valor:
        return "sin clave de grupo" if es_grupo else "campo vacio"
    if valor in {"!", "!!", "*", "!*", "*LK*"}:
        return "bloqueada"
    candidata = valor.lstrip("!")
    alfabetico = r"[./a-zA-Z0-9]"
    formatos = (
        alfabetico + "{13}", "_" + alfabetico + "{19}",
        r"\$1\$" + alfabetico + r"{1,8}\$" + alfabetico + "{22}",
        r"\$5\$(?:rounds=[0-9]+\$)?" + alfabetico + r"{1,16}\$" + alfabetico + "{43}",
        r"\$6\$(?:rounds=[0-9]+\$)?" + alfabetico + r"{1,16}\$" + alfabetico + "{86}",
        r"\$2[abxy]\$[0-9]{2}\$" + alfabetico + "{53}",
        r"\$(?:y|gy)\$" + alfabetico + r"+\$" + alfabetico + r"+\$" + alfabetico + "{43}",
        r"\$7\$" + alfabetico + r"+\$" + alfabetico + "{43}",
    )
    if any(re.fullmatch(formato, candidata) for formato in formatos):
        return "bloqueada" if candidata != valor else "credencial existente"
    return "formato no verificable"


def conflictos_metadatos_cuentas(archivos):
    if os.name != "posix":
        return
    for nombre, modo in zip(BASES_CUENTAS, (0o644, 0o644, 0o600, 0o600)):
        previo = archivos[nombre]
        if previo and (previo.uid, previo.gid, previo.modo) != (0, 0, modo):
            yield (f"/{nombre}: UID:GID {previo.uid}:{previo.gid}, modo {previo.modo:04o}; "
                   f"se requiere root:root y {modo:04o}. Revisar en una copia autorizada.")


def protegida(publica, privada, protegida_existe, nombre, es_grupo, inicializar=False):
    if protegida_existe:
        exigir(privada.keys() == publica.keys(), f"Entradas huérfanas o ausentes en /etc/{nombre}.")
        for clave, fila in publica.items():
            estado = estado_credencial(privada[clave][1], es_grupo)
            exigir(fila[1] == "x", f"/etc/{nombre}: falta la referencia publica x para {clave}.")
            exigir(estado in {"sin clave de grupo", "bloqueada", "credencial existente"},
                   f"/etc/{nombre}: {clave}: {estado} en el campo protegido; requiere recuperacion revisada.")
            if es_grupo:
                exigir(privada[clave][3] == fila[3], "Miembros divergentes entre group y gshadow.")
            else:
                exigir(all(not valor or re.fullmatch(r"-?[0-9]+", valor)
                           for valor in privada[clave][2:]), "Caducidad inválida en shadow.")
        return
    for clave, fila in publica.items():
        if inicializar:
            exigir(fila[1] in {"x", "!", "!!", "*"} or (es_grupo and fila[1] == ""),
                   f"Campo de autenticación inesperado al inicializar /etc/{nombre}.")
        elif not (fila[1] in {"!", "!!", "*"} or (es_grupo and fila[1] == "")):
            raise Bloqueo(f"/etc/{nombre} falta y hay referencias o credenciales que requieren recuperación.")
        fila[1], marca = "x", "!" if fila[1] in {"", "x"} else fila[1]
        privada[clave] = [clave, marca, "", fila[3]] if es_grupo else [clave, marca] + [""] * 7


def ejecutable_lfs(raiz, ruta):
    destino = resolver_lfs(raiz, ruta)
    exigir(destino.is_file() and destino.stat().st_mode & 0o111, f"Falta un ejecutable LFS: {ruta}.")
    return destino


def cuentas(raiz, anteriores, usuario, poner, inicializar=False, altas=None):
    errores = list(conflictos_metadatos_cuentas(anteriores))
    exigir(not errores, " ".join(errores))
    passwd = tabla(anteriores["etc/passwd"], "etc/passwd", 7)
    group = tabla(anteriores["etc/group"], "etc/group", 4)
    shadow = tabla(anteriores["etc/shadow"], "etc/shadow", 9)
    gshadow = tabla(anteriores["etc/gshadow"], "etc/gshadow", 4)
    uids, gids = ids(passwd, 2), ids(group, 2)
    exigir(all(re.fullmatch(r"[0-9]{1,10}", fila[3]) and int(fila[3]) in gids
               for fila in passwd.values()), "Una cuenta tiene un GID primario inválido.")
    exigir("root" in passwd and int(passwd["root"][2]) == 0 and int(passwd["root"][3]) == 0
           and "root" in group and int(group["root"][2]) == 0, "Falta root con UID y GID 0.")
    protegida(passwd, shadow, anteriores["etc/shadow"] is not None, "shadow", False, inicializar)
    protegida(group, gshadow, anteriores["etc/gshadow"] is not None, "gshadow", True, inicializar)
    for nombre, fila in group.items():
        for lista in (fila[3], gshadow[nombre][2]):
            miembros = lista.split(",") if lista else []
            exigir(len(miembros) == len(set(miembros)) and all(m in passwd for m in miembros),
                   "Miembros o administradores de grupo incoherentes.")
    if altas:
        nuevos_u, nuevos_g = altas
        if nuevos_u:
            ejecutable_lfs(raiz, "/usr/bin/false")
        for nombre, gid in sorted(nuevos_g.items()):
            exigir(nombre not in group and gid not in gids, f"Colisión de GID al crear {nombre}.")
            group[nombre] = [nombre, "x", str(gid), ""]
            gshadow[nombre] = [nombre, "!", "", ""]
            gids.add(gid)
        for nombre, (uid, grupo, directorio) in sorted(nuevos_u.items()):
            exigir(nombre not in passwd and uid not in uids, f"Colisión de UID al crear {nombre}.")
            gid = auditoria.GRUPOS[grupo]
            exigir(grupo in group and int(group[grupo][2]) == gid,
                   f"No se puede crear {nombre}: {grupo} debe tener el GID {gid}.")
            passwd[nombre] = [nombre, "x", str(uid), str(gid), "", directorio, "/usr/bin/false"]
            shadow[nombre] = [nombre, "!"] + [""] * 7
            uids.add(uid)
    hogar = None
    if usuario:
        ejecutable_lfs(raiz, "/bin/bash")
        destino = f"home/{usuario}"
        ruta = ruta_simple(raiz, destino)
        if usuario in passwd:
            fila = passwd[usuario]
            estado = ruta.lstat()
            exigir(usuario in group and 1000 <= int(fila[2]) < 60000
                   and 1000 <= int(fila[3]) < 60000 and int(group[usuario][2]) == int(fila[3])
                   and fila[5:] == [f"/{destino}", "/bin/bash"]
                   and stat.S_ISDIR(estado.st_mode) and estado.st_uid == int(fila[2])
                   and estado.st_gid == int(fila[3]), "La cuenta existente o su directorio difieren del plan.")
        else:
            exigir(usuario not in group and not os.path.lexists(ruta)
                   and all(fila[5] != f"/{destino}" for fila in passwd.values()),
                   "El grupo o directorio de la cuenta ya existe.")
            uid = next((n for n in range(1000, 60000) if n not in uids and n not in gids), None)
            exigir(uid is not None, "Sin UID/GID libre en el rango 1000–59999.")
            passwd[usuario] = [usuario, "x", str(uid), str(uid), "", f"/{destino}", "/bin/bash"]
            group[usuario] = [usuario, "x", str(uid), ""]
            shadow[usuario] = [usuario, "!"] + [""] * 7
            gshadow[usuario] = [usuario, "!", "", ""]
            hogar = destino, uid
    for nombre, filas, modo in (("passwd", passwd, 0o644), ("group", group, 0o644),
                                ("shadow", shadow, 0o600), ("gshadow", gshadow, 0o600)):
        poner(f"etc/{nombre}", "".join(":".join(fila) + "\n" for fila in filas.values()), modo)
    return hogar


def planificar_autenticacion(raiz, *, conservar_publicas=False):
    anteriores = {nombre: leer(raiz, nombre) for nombre in BASES_CUENTAS}
    protegidas = sum(anteriores[nombre] is not None for nombre in BASES_CUENTAS[2:])
    exigir(protegidas != 1, "Existe solo una base protegida. Revisar recuperación antes de inicializar.")
    if protegidas == 0:
        for nombre in BASES_CUENTAS[2:]:
            for sufijo in ("-", ".bak", ".old", ".orig"):
                exigir(not os.path.lexists(ruta_simple(raiz, nombre + sufijo)),
                       f"Existe un posible respaldo /{nombre}{sufijo}. Revisar recuperación.")

    cambios = {}

    def poner(nombre, contenido, modo):
        if protegidas == 2:
            return
        previo = anteriores[nombre]
        datos = contenido.encode("utf-8")
        if previo is None:
            cambios[nombre] = Archivo(datos, modo)
        else:
            if not previo.datos.endswith(b"\n"):
                datos = datos[:-1]
            if datos != previo.datos:
                cambios[nombre] = Archivo(datos, previo.modo, previo.uid, previo.gid)

    cuentas(raiz, anteriores, None, poner, inicializar=True)
    if conservar_publicas:
        exigir(not cambios.keys() & set(BASES_CUENTAS[:2]),
               "El plan modificaría /etc/passwd o /etc/group. Se requieren marcadores x existentes.")
    return anteriores, cambios


def campos_version(raiz, nombre, claves):
    ruta = resolver_lfs(raiz, nombre)
    if not ruta.exists():
        exigir(not os.path.lexists(raiz / nombre), f"/{nombre} apunta a un destino ausente.")
        return {}
    ruta_simple(raiz, nombre)
    contenido = texto(leer(raiz, ruta.relative_to(raiz)), nombre)
    campos = {}
    for linea in contenido.splitlines():
        clave, sep, valor = linea.strip().partition("=")
        if not sep or clave not in claves:
            continue
        try:
            elementos = shlex.split(valor, comments=True)
        except ValueError:
            elementos = []
        exigir(len(elementos) == 1 and clave not in campos, f"/{nombre}: campo {clave} ambiguo.")
        campos[clave] = elementos[0]
    return campos


def verificar_version(raiz, aplicar=True):
    esperada = auditoria.REFERENCIA["version"]
    compatibles, notas, conflictos = [], [], []
    try:
        marcador = leer(raiz, "etc/lfs-release")
        if marcador is None:
            notas.append("/etc/lfs-release ausente (opcional según LFS 11.1).")
        elif texto(marcador, "etc/lfs-release").strip() == esperada:
            compatibles.append("/etc/lfs-release")
        else:
            conflictos.append(f"/etc/lfs-release declara una versión distinta de {esperada}.")
    except (Bloqueo, OSError):
        conflictos.append("/etc/lfs-release no se pudo verificar de forma segura.")

    for nombre, clave_id, claves_version, id_lfs in (
        ("etc/os-release", "ID", ("VERSION", "VERSION_ID"), {"lfs"}),
        ("usr/lib/os-release", "ID", ("VERSION", "VERSION_ID"), {"lfs"}),
        ("etc/lsb-release", "DISTRIB_ID", ("DISTRIB_RELEASE",), {"lfs", "Linux From Scratch"}),
    ):
        try:
            campos = campos_version(raiz, nombre, {clave_id, *claves_version})
        except (Bloqueo, OSError):
            conflictos.append(f"/{nombre} no se pudo verificar de forma segura.")
            continue
        identidad = campos.get(clave_id)
        versiones = {campos[clave] for clave in claves_version if clave in campos}
        if identidad is not None and identidad not in id_lfs:
            conflictos.append(f"/{nombre} identifica un sistema distinto de LFS.")
        elif versiones - {esperada}:
            conflictos.append(f"/{nombre} declara una versión distinta de {esperada}.")
        elif identidad in id_lfs and esperada in versiones:
            compatibles.append(f"/{nombre}")
        elif campos:
            notas.append(f"/{nombre} ofrece identificación incompleta.")

    for ruta, campo in (("usr/lib/pkgconfig/systemd.pc", "Version:"),
                        ("usr/lib/pkgconfig/libsystemd.pc", "Version:"),
                        ("var/log/lfs-build.log", "LFS_VERSION=")):
        try:
            destino = ruta_simple(raiz, ruta)
            if destino.exists() and destino.lstat().st_size > 2_000_000:
                notas.append(f"/{ruta}: revisar evidencia extensa por separado.")
                continue
            archivo = leer(raiz, ruta)
            if archivo is None:
                continue
            valores = {linea[len(campo):].strip() for linea in texto(archivo, ruta).splitlines()
                       if linea.startswith(campo)}
        except (Bloqueo, OSError):
            notas.append(f"/{ruta}: evidencia complementaria no verificable.")
            continue
        if ruta.endswith(".pc"):
            if len(valores) == 1 and re.fullmatch(r"[0-9]+(?:[.][0-9]+)*", next(iter(valores))):
                notas.append(f"/{ruta}: version de componente {next(iter(valores))}; evidencia complementaria.")
        elif valores:
            if valores != {esperada}:
                conflictos.append(f"/{ruta}: declaracion de construccion incompatible o ambigua.")
            else:
                notas.append(f"/{ruta}: construccion declara {esperada}; evidencia complementaria.")

    if compatibles and not conflictos:
        notas.append(f"{esperada} declarado por " + ", ".join(compatibles) + ".")
    elif not compatibles:
        notas.append(f"Evidencia insuficiente de {esperada} para aplicar; version indeterminada.")
    if aplicar:
        exigir(not conflictos, " ".join(conflictos))
        exigir(compatibles, notas[-1])
    return notas, conflictos


def auditar(raiz, *, inventario_gid=False, exigir_grafo=True):
    originales, errores = {}, []
    for nombre in BASES_CUENTAS:
        try:
            originales[nombre] = leer(raiz, nombre)
        except (Bloqueo, OSError):
            errores.append(f"/{nombre}: lectura segura imposible; revisar tipo, propietario o permisos.")
    if errores:
        return ({}, {}), [], errores
    for nombre, campos, indice in zip(BASES_CUENTAS, (7, 4, 9, 4), (2, 2, None, None)):
        errores.extend(auditoria.estructura(texto(originales[nombre], nombre), campos, nombre, indice))
    if errores:
        return ({}, {}), [], errores + list(conflictos_metadatos_cuentas(originales))
    errores.extend(conflictos_metadatos_cuentas(originales))
    for nombre, es_grupo in (("etc/shadow", False), ("etc/gshadow", True)):
        for cuenta, fila in tabla(originales[nombre], nombre, 4 if es_grupo else 9).items():
            estado = estado_credencial(fila[1], es_grupo)
            if estado not in {"sin clave de grupo", "bloqueada", "credencial existente"}:
                errores.append(f"/{nombre}: {cuenta}: {estado} en el campo protegido; requiere revision.")
    passwd = tabla(originales["etc/passwd"], "etc/passwd", 7)
    group = tabla(originales["etc/group"], "etc/group", 4)
    gids = ids(group, 2)
    errores.extend(f"{nombre}: GID primario inválido o ausente."
                   for nombre, fila in passwd.items()
                   if not re.fullmatch(r"[0-9]{1,10}", fila[3]) or int(fila[3]) not in gids)
    errores.extend(auditoria.conflictos(passwd, {n: v[0] for n, v in auditoria.USUARIOS.items()}, "UID"))
    errores.extend(auditoria.conflictos(group, auditoria.GRUPOS, "GID"))
    try:
        planificar_autenticacion(raiz)
    except Bloqueo as fallo:
        if not errores or not any("campo protegido" in error for error in errores):
            errores.append(str(fallo))
    grafo = auditoria.unidades_habilitadas(raiz, resolver_lfs, Bloqueo)
    usuarios, grupos, notas, fallos = auditoria.requisitos(raiz, resolver_lfs, passwd, group, grafo)
    if exigir_grafo:
        errores.extend(f"Grafo indeterminado: {fallo}" for fallo in grafo.indeterminadas)
    else:
        notas.extend(f"Grafo indeterminado: {fallo}" for fallo in grafo.indeterminadas)
    notas.extend(f"Advertencia del grafo: {mensaje}" for mensaje in grafo.advertencias)
    notas.extend(f"{nombre}: unidad especial implicita de systemd, sin archivo de unidad."
                 for nombre in sorted(grafo.implicitas))
    for nombre in sorted(grafo.enmascaradas):
        notas.append(f"{nombre}: excluida del grafo por mascara.")
    for nombre, motivos in sorted(grafo.motivos.items()):
        if nombre.endswith((".service", ".socket")):
            modo = "por evento" if all(condicional for _, _, condicional in motivos) else "en arranque"
            aristas = ", ".join(f"{origen or 'arranque'} ({tipo})"
                                for origen, tipo, _ in sorted(motivos))
            notas.append(f"{nombre}: alcanzable {modo} desde {aristas}.")
    if not grafo.indeterminadas:
        for nombre in sorted(auditoria.nombres_instalados(raiz, resolver_lfs) - grafo.configuraciones.keys()
                             - grafo.enmascaradas):
            if "@." not in nombre:
                notas.append(f"{nombre}: activacion no confirmada desde default.target.")
    shadow = tabla(originales["etc/shadow"], "etc/shadow", 9)
    notas.extend(consola.estado_cuentas(raiz, resolver_lfs, passwd, shadow))
    nuevas_u, nuevos_g, detalle, desconocidos = auditoria.altas(
        passwd, group, usuarios, grupos, grafo.configuraciones)
    por_uid = {int(fila[2]): nombre for nombre, fila in passwd.items()}
    for unidad, identidad in sorted(usuarios):
        nombre = por_uid.get(int(identidad)) if identidad.isdecimal() else identidad
        if nombre not in auditoria.USUARIOS or nombre == "root":
            continue
        if nombre in passwd:
            hogar, shell = passwd[nombre][5:]
            if shell not in {"/usr/bin/false", "/bin/false", "/usr/sbin/nologin", "/sbin/nologin"}:
                errores.append(f"{unidad}: {nombre}: requiere shell no interactiva; revisar manualmente.")
            else:
                try:
                    ejecutable_lfs(raiz, shell)
                except (Bloqueo, OSError):
                    errores.append(f"{unidad}: {nombre}: no se pudo verificar la shell no interactiva.")
        elif nombre in nuevas_u:
            hogar = nuevas_u[nombre][2]
        else:
            continue
        if hogar != "/dev/null" and (not hogar.startswith("/") or not resolver_lfs(raiz, hogar).is_dir()):
            notas.append(f"{unidad}: {nombre}: directorio de cuenta no disponible offline; revisar su creacion en arranque.")
    if inventario_gid:
        notas.extend(auditoria.revisar_dependencias_gid(raiz, resolver_lfs, group))
    notas.extend(detalle)
    for nombre, anterior in originales.items():
        modo = 0o644 if nombre in BASES_CUENTAS[:2] else 0o600
        if anterior is None:
            notas.append(f"/{nombre} ausente.")
        elif (anterior.modo, anterior.uid, anterior.gid) != (modo, 0, 0):
            notas.append(f"/{nombre}: revisar metadatos; se espera root:root y {modo:04o}.")
    return (nuevas_u, nuevos_g), notas, errores + fallos + desconocidos


def planificar_cuentas(raiz, altas):
    anteriores = {nombre: leer(raiz, nombre) for nombre in BASES_CUENTAS}
    exigir(all(anteriores[nombre] is not None for nombre in BASES_CUENTAS[2:]),
           "El alcance de cuentas de servicio requiere shadow y gshadow inicializados.")
    cambios = {}

    def poner(nombre, contenido, modo):
        previo = anteriores[nombre]
        datos = contenido.encode("utf-8")
        if previo and not previo.datos.endswith(b"\n"):
            datos = datos[:-1]
        nuevo = Archivo(datos, modo)
        if nuevo != previo:
            cambios[nombre] = nuevo

    cuentas(raiz, anteriores, None, poner, altas=altas)
    return anteriores, cambios


def directivas(contenido):
    return [linea.split("#", 1)[0].split() for linea in contenido.splitlines()
            if linea.split("#", 1)[0].strip()]


def verificar_init(raiz):
    systemd = ejecutable_lfs(raiz, "/usr/lib/systemd/systemd")
    exigir(ejecutable_lfs(raiz, "/sbin/init").samefile(systemd), "/sbin/init no apunta a systemd.")
    estado = systemd.stat()
    if os.name == "posix":
        exigir(estado.st_uid == 0 and not estado.st_mode & 0o022,
               "El binario de systemd carece de protección de escritura de root.")
    with systemd.open("rb") as binario:
        exigir(binario.read(4) == b"\x7fELF", "El binario de systemd del destino no tiene cabecera ELF.")


def verificar_systemd(raiz):
    verificar_init(raiz)
    for unidad in ("default.target", "multi-user.target", "systemd-journald.service",
                   "systemd-udevd.service", "getty@.service"):
        destino = auditoria.archivo_unidad(raiz, resolver_lfs, unidad)
        exigir(destino is not None, f"Falta la unidad systemd {unidad}.")
        exigir(auditoria.unidad_valida(raiz, destino), f"Unidad inválida o enmascarada: {unidad}.")


def verificar_locale(raiz):
    archivo = resolver_lfs(raiz, "/usr/lib/locale/locale-archive")
    exigir(archivo.is_file() and archivo.stat().st_size > 0,
           "No se encontró un archivo de locales de LFS verificable.")
    nombres = consultar("localedef", "--list-archive", str(archivo)).splitlines()
    exigir(any(re.fullmatch(r"es_HN\.utf-?8", nombre, re.IGNORECASE) for nombre in nombres),
           f"{LOCALE} no figura en el archivo de locales de LFS.")


def modulos_nss_faltantes(raiz):
    return [f"No se encontró el módulo NSS {modulo} en LFS."
            for modulo in ("systemd", "mymachines", "resolve", "myhostname")
            if not resolver_lfs(raiz, f"/usr/lib/libnss_{modulo}.so.2").is_file()]


def planificar(raiz, uuid, hostname, usuario, bloqueos=None, *, solo_sistema=False):
    nombres = ("etc/fstab", "etc/hostname", "etc/hosts", "etc/nsswitch.conf")
    if not solo_sistema:
        nombres += BASES_CUENTAS + ("etc/locale.conf",)
    anteriores = {nombre: leer(raiz, nombre) for nombre in nombres}
    cambios = {}
    mensajes = []

    def poner(nombre, contenido, modo=0o644):
        previo = anteriores[nombre]
        datos = contenido.encode("utf-8")
        if previo is None:
            cambios[nombre] = Archivo(datos, modo)
        elif datos != previo.datos:
            cambios[nombre] = Archivo(datos, previo.modo, previo.uid, previo.gid)

    hogar = None
    if not solo_sistema:
        try:
            hogar = cuentas(raiz, anteriores, usuario, poner)
        except (Bloqueo, OSError) as error:
            if bloqueos is None:
                raise
            bloqueos.append(str(error))
    fstab = directivas(texto(anteriores["etc/fstab"], "etc/fstab"))
    entrada = [f"UUID={uuid}", "/", "ext4", "defaults", "0", "1"]
    if anteriores["etc/fstab"] is None:
        poner("etc/fstab", "\t".join(entrada) + "\n")
    else:
        exigir(all(len(fila) == 6 and all(v.isdigit() for v in fila[4:]) for fila in fstab),
               "Formato de fstab incompatible.")
        raices = [fila for fila in fstab if fila[1] == "/"]
        exigir(len(raices) == 1 and raices[0] == entrada,
               "La entrada existente de / en fstab difiere del plan.")
        if len(fstab) > 1:
            mensajes.append("Se conservan entradas adicionales de fstab. Revisarlas antes del arranque.")
    if not solo_sistema:
        locale = texto(anteriores["etc/locale.conf"], "etc/locale.conf")
        if anteriores["etc/locale.conf"] is None:
            poner("etc/locale.conf", f"LANG={LOCALE}\n")
        else:
            lang = [linea.strip() for linea in locale.splitlines() if linea.strip().startswith("LANG=")]
            exigir(lang in ([f"LANG={LOCALE}"], [f'LANG="{LOCALE}"'], [f"LANG='{LOCALE}'"]),
                   "LANG existente ausente, duplicado o distinto de es_HN.UTF-8.")
    nss = anteriores["etc/nsswitch.conf"]
    if nss is None:
        poner("etc/nsswitch.conf", NSS)
    else:
        exigir(directivas(texto(nss, "etc/nsswitch.conf")) == directivas(NSS),
               "La política NSS existente difiere de la propuesta.")
    if hostname:
        existente = anteriores["etc/hostname"]
        if existente is None:
            poner("etc/hostname", hostname + "\n")
        else:
            exigir(texto(existente, "etc/hostname").strip() == hostname,
                   "El hostname existente difiere del solicitado.")
        hosts = texto(anteriores["etc/hosts"], "etc/hosts")
        lineas = directivas(hosts)
        try:
            for fila in lineas:
                exigir(len(fila) >= 2, "Entrada sin nombres en /etc/hosts.")
                ipaddress.ip_address(fila[0])
        except ValueError:
            raise Bloqueo("Dirección inválida en /etc/hosts.") from None
        locales = [(fila[0], alias.lower()) for fila in lineas for alias in fila[1:]]
        nuevas = []
        if not any((ip, "localhost") in locales for ip in ("127.0.0.1", "::1")):
            nuevas.append("127.0.0.1\tlocalhost")
        entradas = [ip for ip, alias in locales if alias == hostname]
        exigir(len(set(entradas)) <= 1 and all(ipaddress.ip_address(ip).is_loopback for ip in entradas),
               "Asociación existente del hostname ambigua o fuera del bucle local.")
        if not entradas:
            nuevas.append(f"127.0.1.1\t{hostname}")
        if nuevas:
            prefijo = hosts + ("\n" if hosts and not hosts.endswith("\n") else "")
            poner("etc/hosts", prefijo + "\n".join(nuevas) + "\n")
    return anteriores, cambios, hogar, mensajes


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


def escribir(ruta, archivo):
    fd, temporal = tempfile.mkstemp(prefix=".krn-010-", dir=ruta.parent)
    try:
        with os.fdopen(fd, "wb") as salida:
            salida.write(archivo.datos)
            salida.flush()
            propietario(temporal, archivo.uid, archivo.gid)
            os.chmod(temporal, archivo.modo)
            os.fsync(salida.fileno())
        os.replace(temporal, ruta)
        sincronizar(ruta.parent)
    finally:
        if os.path.lexists(temporal):
            os.unlink(temporal)


def aplicar(raiz, anteriores, cambios, hogar, uuid, verificar, validar_resultado, respaldar_todo=False,
            preservar_metadatos_respaldo=False):
    # El llamador mantiene el bloqueo. El manifiesto se sincroniza antes del primer cambio.
    verificar()
    exigir(all(leer(raiz, nombre) == anterior for nombre, anterior in anteriores.items()),
           "La configuración cambió después de preparar el plan.")
    respaldo = Path(tempfile.mkdtemp(prefix=".krn-010-respaldo-", dir=raiz))
    manifiesto = {"uuid": uuid, "archivos": [], "hogar_nuevo": hogar[0] if hogar else None,
                  "uid_gid_hogar": hogar[1] if hogar else None}
    for numero, nombre in enumerate(anteriores if respaldar_todo else cambios):
        anterior = anteriores[nombre]
        copia = f"{numero:02d}.bak" if anterior else None
        entrada = {"ruta": nombre, "copia": copia}
        if nombre in cambios:
            nuevo = cambios[nombre]
            entrada.update(sha256_aplicado=hashlib.sha256(nuevo.datos).hexdigest(),
                           modo_aplicado=f"{nuevo.modo:04o}",
                           uid_aplicado=nuevo.uid, gid_aplicado=nuevo.gid)
        else:
            entrada["modificado"] = False
        if anterior:
            escribir(respaldo / copia, anterior if preservar_metadatos_respaldo else Archivo(anterior.datos, 0o600))
            entrada.update(modo=f"{anterior.modo:04o}", uid=anterior.uid, gid=anterior.gid)
        manifiesto["archivos"].append(entrada)
    escribir(respaldo / "manifiesto.json", Archivo(json.dumps(manifiesto, indent=2).encode(), 0o600))
    sincronizar(raiz)
    print(f"Respaldo: {respaldo.name}/manifiesto.json", flush=True)
    intentados = []
    hogar_creado = None
    try:
        for nombre, nuevo in cambios.items():
            verificar()
            exigir(leer(raiz, nombre) == anteriores[nombre], f"/{nombre} cambió durante la aplicación.")
            intentados.append(nombre)
            escribir(ruta_simple(raiz, nombre), nuevo)
        if hogar:
            verificar()
            ruta, uid = hogar
            destino = ruta_simple(raiz, ruta)
            destino.mkdir(mode=0o700)
            hogar_creado = destino
            propietario(destino, uid, uid)
            destino.chmod(0o700)
            sincronizar(destino)
            sincronizar(destino.parent)
        verificar()
        exigir(all(leer(raiz, nombre) == archivo for nombre, archivo in cambios.items()),
               "La verificación de los archivos escritos falló.")
        validar_resultado()
    except (Exception, KeyboardInterrupt) as error:
        try:
            verificar()
            for nombre in reversed(intentados):
                verificar()
                actual = leer(raiz, nombre)
                anterior = anteriores[nombre]
                if actual == anterior:
                    continue
                exigir(actual == cambios[nombre], f"/{nombre} cambió durante la reversión.")
                ruta = ruta_simple(raiz, nombre)
                if anterior:
                    escribir(ruta, anterior)
                else:
                    ruta.unlink()
                    sincronizar(ruta.parent)
            if hogar_creado:
                verificar()
                hogar_creado.rmdir()
                sincronizar(hogar_creado.parent)
        except (Exception, KeyboardInterrupt) as fallo:
            raise Bloqueo(f"Aplicación fallida y reversión incompleta: {fallo}. Usar {respaldo.name}.") from error
        raise Bloqueo(f"Aplicación interrumpida; archivos revertidos. Respaldo: {respaldo.name}.") from error


def interrumpir(_senal, _marco):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--dry-run", action="store_true")
    modos.add_argument("--apply", action="store_true")
    modos.add_argument("--diagnose", action="store_true", help="Audita la raíz en solo lectura.")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--device", required=True, type=Path)
    parser.add_argument("--uuid", required=True, type=str.lower)
    parser.add_argument("--hostname")
    parser.add_argument("--user")
    alcance = parser.add_mutually_exclusive_group()
    alcance.add_argument("--service-accounts", action="store_true",
                         help="Completa las identidades requeridas por unidades instaladas.")
    alcance.add_argument("--initialize-auth", action="store_true",
                         help="Inicializa exclusivamente las bases protegidas de autenticación.")
    alcance.add_argument("--system-config", action="store_true",
                         help="Configura exclusivamente fstab, hostname, hosts y NSS.")
    parser.add_argument("--preserve-public-auth", action="store_true",
                        help="Bloquea la inicialización si requiere modificar passwd o group.")
    args = parser.parse_args()
    exigir(sys.platform == "linux" and os.geteuid() == 0, "Ejecuta desde Ubuntu Live con sudo.")

    exigir(args.root.is_absolute() and args.device.is_absolute(), "Indica rutas absolutas.")
    exigir(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", args.uuid), "UUID inválido.")
    if args.hostname:
        exigir(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.hostname)
               and args.hostname != "localhost", "Hostname simple inválido.")
    if args.user:
        exigir(re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", args.user) and args.user != "root",
               "Nombre de cuenta normal inválido.")
    exigir(not args.preserve_public_auth or args.initialize_auth,
           "--preserve-public-auth requiere --initialize-auth.")
    if args.service_accounts or args.diagnose:
        exigir(args.hostname is None and args.user is None and not args.initialize_auth and not args.system_config,
               "El alcance seleccionado solo opera sobre las bases de cuentas.")
    elif args.initialize_auth:
        exigir(args.hostname is None and args.user is None,
               "--initialize-auth solo opera sobre las bases de cuentas.")
    elif args.system_config:
        exigir(args.hostname and args.user is None, "--system-config requiere --hostname y rechaza --user.")
    else:
        exigir(args.dry_run or (args.hostname and args.user), "--apply requiere --hostname y --user.")
    raiz = args.root.resolve(strict=True)
    dispositivo = args.device.resolve(strict=True)
    modo = "ro" if args.dry_run or args.diagnose else "rw"
    inicial = identidad(raiz, dispositivo, args.uuid, modo)

    def verificar():
        exigir(identidad(raiz, dispositivo, args.uuid, modo) == inicial, "Cambió la identidad del montaje.")

    print(f"Volumen ext4 validado: {raiz} ({dispositivo}, UUID {args.uuid}, {modo}).")
    notas_version, conflictos_version = verificar_version(raiz, aplicar=args.apply)
    for detalle in notas_version:
        print(f"[VERSIÓN] {detalle}")
    if args.apply:
        verificar_init(raiz)
    if args.diagnose or args.dry_run:
        try:
            verificar_init(raiz)
        except (Bloqueo, OSError) as error:
            print(f"[REVISAR] {error}")
        else:
            print("[VERSIÓN] /sbin/init resuelve al ELF de systemd. La edición se verifica por separado.")
        try:
            for detalle in consola.diagnosticar(raiz, resolver_lfs, consola.consultar_elf):
                print(f"[CONSOLA] {detalle}")
        except (Bloqueo, OSError):
            print("[REVISAR] No fue posible resolver la configuracion de consola de forma segura.")
    altas, detalles, bloqueos = auditar(raiz, inventario_gid=args.diagnose,
                                         exigir_grafo=args.diagnose or args.service_accounts)
    bloqueos.extend(conflictos_version)
    for detalle in detalles:
        print(f"[AUDITORÍA] {detalle}")
    if args.diagnose or bloqueos:
        for bloqueo in bloqueos:
            print(f"[BLOQUEADO] {bloqueo}")
        if bloqueos:
            print("[PENDIENTE] Correccion incompleta: quedan conflictos por resolver.")
            return 2
        try:
            verificar_systemd(raiz)
        except (Bloqueo, OSError) as error:
            print(f"[REVISAR] {error}")
            return 2
        return 2 if any(altas) or any(detalle.startswith("/etc/") for detalle in detalles) else 0
    if not (args.initialize_auth or args.system_config or args.service_accounts):
        for operacion in (verificar_systemd, verificar_locale):
            try:
                operacion(raiz)
            except (Bloqueo, OSError, subprocess.SubprocessError) as error:
                bloqueos.append(str(error))
    if not (args.initialize_auth or args.service_accounts):
        bloqueos.extend(modulos_nss_faltantes(raiz))
    try:
        if args.service_accounts:
            verificar_systemd(raiz)
            anteriores, cambios = planificar_cuentas(raiz, altas)
            hogar, mensajes = None, []
        elif args.initialize_auth:
            anteriores, cambios = planificar_autenticacion(
                raiz, conservar_publicas=args.preserve_public_auth)
            hogar, mensajes = None, []
            if cambios:
                mensajes.append("La inicialización requiere confirmar que no hay credenciales que recuperar.")
        else:
            anteriores, cambios, hogar, mensajes = planificar(
                raiz, args.uuid, args.hostname, args.user, bloqueos, solo_sistema=args.system_config)
    except (Bloqueo, OSError) as error:
        bloqueos.append(str(error))
    else:
        for nombre in cambios:
            accion = "Crear" if anteriores[nombre] is None else "Actualizar"
            print(f"[PLAN] {accion} /{nombre}.")
        if hogar:
            print(f"[PLAN] Crear /{hogar[0]} y cuenta bloqueada con UID/GID {hogar[1]}.")
        for mensaje in mensajes:
            print(f"[REVISAR] {mensaje}")
        if not cambios and not hogar:
            print("[PLAN] Sin cambios de archivos.")
    if not (args.initialize_auth or args.system_config or args.service_accounts):
        for parametro, opcion in ((args.hostname, "--hostname"), (args.user, "--user")):
            if parametro is None:
                print(f"[REVISAR] Define {opcion} antes de aplicar.")
    for bloqueo in bloqueos:
        print(f"[BLOQUEADO] {bloqueo}")
    if bloqueos:
        return 2
    if args.dry_run or (not cambios and not hogar):
        return 0
    exigir(sys.stdin.isatty(), "La confirmación exige una terminal interactiva.")
    exigir(input("Escribe el UUID completo para aplicar: ") == args.uuid, "Confirmación incorrecta.")
    if args.service_accounts and any(altas):
        frase = "REVISÉ IDENTIDADES Y REFERENCIAS"
        exigir(input(f"Confirma el inventario de servicios, propietarios y ACL escribiendo {frase}: ") == frase,
               "Revisión de identidades sin confirmar.")
    if args.initialize_auth:
        frase = "INICIALIZAR SIN RECUPERAR CREDENCIALES"
        print("Confirma que autorizas crear las bases protegidas con contraseñas bloqueadas "
              "y que no hay credenciales recuperables que deban conservarse.")
        exigir(input(f"Para autorizar, escribe {frase}: ") == frase,
               "Inicialización de autenticación sin autorizar.")
    import fcntl

    descriptor = os.open(raiz, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        exigir((os.fstat(descriptor).st_dev, os.fstat(descriptor).st_ino) == inicial[:2],
               "El descriptor no corresponde al montaje validado.")
        verificar()
        signal.signal(signal.SIGTERM, interrumpir)
        raiz_fijada = Path(f"/proc/self/fd/{descriptor}")
        verificar_version(raiz_fijada)
        verificar_init(raiz_fijada)
        altas_actuales, _, errores = auditar(raiz_fijada, exigir_grafo=args.service_accounts)
        exigir(not errores, "La auditoría detectó conflictos tras la confirmación: " + " ".join(errores))
        exigir(altas_actuales == altas, "La auditoría cambió tras la confirmación.")
        if args.service_accounts:
            verificar_systemd(raiz_fijada)
            exigir(planificar_cuentas(raiz_fijada, altas_actuales) == (anteriores, cambios),
                   "El plan de cuentas cambió tras la confirmación.")
        elif args.initialize_auth:
            exigir(planificar_autenticacion(raiz_fijada, conservar_publicas=args.preserve_public_auth)
                   == (anteriores, cambios),
                   "El plan de autenticación cambió tras la confirmación.")
        elif args.system_config:
            faltantes = modulos_nss_faltantes(raiz_fijada)
            exigir(not faltantes, " ".join(faltantes))
        else:
            verificar_systemd(raiz)
            verificar_locale(raiz)

        def validar_resultado():
            if args.service_accounts:
                pendientes, _, errores = auditar(raiz_fijada)
                exigir(not errores and not any(pendientes), "Quedaron requisitos de cuentas pendientes.")
                _, adicionales = planificar_cuentas(raiz_fijada, pendientes)
                nuevo_hogar = None
            elif args.initialize_auth:
                _, adicionales = planificar_autenticacion(
                    raiz_fijada, conservar_publicas=args.preserve_public_auth)
                nuevo_hogar = None
            else:
                _, adicionales, nuevo_hogar, _ = planificar(
                    raiz_fijada, args.uuid, args.hostname, args.user, solo_sistema=args.system_config)
            exigir(not adicionales and not nuevo_hogar, "El estado resultante difiere del plan.")

        aplicar(raiz_fijada, anteriores, cambios, hogar, args.uuid, verificar, validar_resultado,
                respaldar_todo=args.initialize_auth)
    finally:
        os.close(descriptor)
    if args.service_accounts:
        print("Bases de cuentas verificadas. Las nuevas cuentas están bloqueadas.")
    elif args.initialize_auth:
        print("Bases protegidas inicializadas. Las nuevas credenciales están bloqueadas.")
    else:
        print("Configuración estática aplicada. Arranque e inicio de sesión pendientes de verificar.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bloqueo, OSError, subprocess.SubprocessError, ValueError, KeyError, KeyboardInterrupt) as error:
        print(f"[ERROR] {error or 'Operación interrumpida.'}", file=sys.stderr)
        sys.exit(1)
