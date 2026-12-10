"""Inventario estático de identidades para el configurador KRN-010."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
from xml.etree import ElementTree


REFERENCIA = json.loads(Path(__file__).with_name("referencia-lfs.json").read_text(encoding="utf-8"))
GRUPOS = REFERENCIA["grupos"]
USUARIOS = REFERENCIA["cuentas_uid_grupo_hogar"]
RUTAS_UNIDADES = (
    "/etc/systemd/system.control", "/etc/systemd/system", "/etc/systemd/system.attached",
    "/usr/local/lib/systemd/system", "/usr/lib/systemd/system", "/lib/systemd/system",
)
CAMPOS_SERVICIO = {"User", "Group", "SupplementaryGroups", "DynamicUser", "PAMName", "ExecStart"}
CAMPOS_UNIDAD = {"Requires", "Requisite", "BindsTo", "Wants", "After", "Before"}
CAMPOS_SOCKET = {"SocketUser", "SocketGroup"}


def conflictos(filas, referencia, tipo):
    por_id = {int(fila[2]): nombre for nombre, fila in filas.items()}
    for nombre, numero in referencia.items():
        if nombre in filas and int(filas[nombre][2]) != numero:
            yield f"{tipo} {nombre}: ID existente {int(filas[nombre][2])}, LFS requiere {numero}."
        if numero in por_id and por_id[numero] != nombre:
            yield f"{tipo} {numero}: {por_id[numero]} ocupa el ID reservado a {nombre} por LFS."


def estructura(contenido, cantidad, archivo, indice=None):
    """Acumula los duplicados y errores sin imprimir filas ni campos sensibles."""
    nombres, numeros, errores = Counter(), Counter(), []
    for linea, registro in enumerate(contenido.splitlines(), 1):
        fila = registro.split(":")
        if len(fila) != cantidad or not re.fullmatch(r"[a-zA-Z0-9_.-]+\$?", fila[0]):
            errores.append(f"/{archivo}:{linea}: estructura o nombre inválido.")
            continue
        nombres[fila[0]] += 1
        if indice is not None:
            valor = fila[indice]
            if re.fullmatch(r"[0-9]{1,10}", valor) and int(valor) < 2**32 - 1:
                numeros[int(valor)] += 1
            else:
                errores.append(f"/{archivo}:{linea}: identificador inválido.")
    errores.extend(f"/{archivo}: nombre duplicado {n}." for n, veces in nombres.items() if veces > 1)
    tipo = "UID" if archivo == "etc/passwd" else "GID"
    errores.extend(f"/{archivo}: {tipo} duplicado {n}." for n, veces in numeros.items() if veces > 1)
    return errores


def directivas(ruta, seccion, campos):
    """Conserva las asignaciones en orden, incluidos los reinicios de listas."""
    datos = ruta.read_text(encoding="utf-8")
    datos = re.sub(r"\\\n(?:[ \t]*[#;][^\n]*\n)*", " ", datos)
    activa = False
    for linea in datos.splitlines():
        linea = linea.strip()
        if linea.startswith("["):
            activa = linea == f"[{seccion}]"
        elif activa and linea and linea[0] not in "#;" and "=" in linea:
            clave, valor = map(str.strip, linea.split("=", 1))
            if clave in campos:
                yield clave, valor


def archivo_unidad(raiz, resolver, nombre):
    for base in RUTAS_UNIDADES:
        padre = resolver(raiz, base)
        if os.path.lexists(padre / nombre):
            return resolver(raiz, f"{base}/{nombre}")
    return None


def unidad_valida(raiz, ruta):
    return ruta is not None and ruta != raiz / "dev/null" and ruta.is_file() and ruta.stat().st_size > 0


def unidades(raiz, resolver):
    for nombre in sorted(nombres_instalados(raiz, resolver)):
        archivo, valores = configuracion_unidad(raiz, resolver, nombre)
        yield nombre, archivo, valores


def nombres_instalados(raiz, resolver):
    bases = [(base, resolver(raiz, base)) for base in RUTAS_UNIDADES]
    nombres = sorted({entrada.name for _, base in bases if base.is_dir()
                      for entrada in base.iterdir()
                      if entrada.name.endswith((".service", ".socket"))})
    instancias = set()
    for _, base in bases:
        if base.is_dir():
            for directorio in base.iterdir():
                if directorio.name.endswith((".wants", ".requires", ".upholds")) and directorio.is_dir() \
                        and not directorio.is_symlink():
                    instancias.update(p.name for p in directorio.iterdir()
                                      if "@" in p.name and not p.name.endswith("@.service")
                                      and p.name.endswith(".service"))
    return set(nombres) | instancias


def configuracion_unidad(raiz, resolver, nombre):
    bases = RUTAS_UNIDADES
    prefijo, _, resto = nombre.partition("@")
    plantilla = prefijo + "@." + nombre.rsplit(".", 1)[1] if resto else nombre
    candidatos = (nombre, plantilla) if nombre != plantilla else (nombre,)
    archivo = next((ruta for candidato in candidatos
                    if (ruta := archivo_unidad(raiz, resolver, candidato)) is not None), None)
    if not unidad_valida(raiz, archivo):
        return archivo, None
    tipo = nombre.rsplit(".", 1)[1]
    niveles = [tipo + ".d"]
    trozos = prefijo.split("-") if resto else nombre.split("-")
    niveles.extend("-".join(trozos[:i]) + f"-.{tipo}.d" for i in range(1, len(trozos)))
    niveles.append(plantilla + ".d")
    if nombre != plantilla:
        niveles.append(nombre + ".d")
    ajustes = {}
    for nivel in niveles:
        for base in reversed(bases):
            ruta = resolver(raiz, f"{base}/{nivel}")
            if ruta.is_dir():
                for entrada in sorted(ruta.glob("*.conf")):
                    ajustes[entrada.name] = resolver(raiz, f"{base}/{nivel}/{entrada.name}")
    valores = {}
    for ruta in (archivo, *(ajustes[n] for n in sorted(ajustes))):
        if ruta == raiz / "dev/null":
            continue
        if not ruta.is_file():
            valores = None
            break
        seccion, campos = ("Service", CAMPOS_SERVICIO) if tipo == "service" else ("Socket", CAMPOS_SOCKET)
        for bloque, llaves in (("Unit", CAMPOS_UNIDAD), (seccion, campos)):
            for clave, valor in directivas(ruta, bloque, llaves):
                if clave in CAMPOS_UNIDAD or (clave == "SupplementaryGroups" and valor):
                    valor = " ".join(filter(None, (valores.get(clave), valor)))
                valores[clave] = valor
    return archivo, valores


def requisitos(raiz, resolver, passwd, group):
    usuarios, grupos, notas, errores = set(), set(), [], []
    for nombre, archivo, valores in unidades(raiz, resolver):
        if not re.fullmatch(r"[a-zA-Z0-9_.@:\\-]+", nombre):
            errores.append("Nombre de unidad no interpretable.")
            continue
        if archivo == raiz / "dev/null" or (archivo and archivo.is_file() and archivo.stat().st_size == 0):
            continue
        if valores is None or archivo is None:
            errores.append(f"{nombre}: archivo o drop-in no resoluble.")
            continue
        valor_dinamico = valores.get("DynamicUser", "").lower()
        if valor_dinamico not in {"", "yes", "true", "1", "on", "no", "false", "0", "off"}:
            errores.append(f"{nombre}: DynamicUser no interpretable.")
            continue
        dinamico = valor_dinamico in {"yes", "true", "1", "on"}
        try:
            for clave, destino, existentes in (
                ("User", usuarios, passwd), ("Group", grupos, group),
                ("SocketUser", usuarios, passwd), ("SocketGroup", grupos, group),
                ("SupplementaryGroups", grupos, group),
            ):
                elementos = shlex.split(valores.get(clave, ""))
                if clave != "SupplementaryGroups" and len(elementos) > 1:
                    raise ValueError()
                if dinamico and clave == "User" and not elementos:
                    elementos = [valores.get("Group") or nombre.removesuffix(".service")]
                for identidad in elementos:
                    if "%" in identidad and "@." in nombre:
                        notas.append(f"{nombre}: revisar {clave} por instancia.")
                        continue
                    instancia = nombre.partition("@")[2].rsplit(".", 1)[0]
                    identidad = identidad.replace("%i", instancia) if instancia else identidad
                    if (dinamico and clave in {"User", "Group"}
                            and not identidad.isdecimal() and identidad not in existentes):
                        continue
                    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\$?", identidad):
                        raise ValueError()
                    destino.add((nombre, identidad))
            if dinamico:
                notas.append(f"{nombre}: DynamicUser activo.")
            if valores.get("PAMName"):
                notas.append(f"{nombre}: revisar también las reglas PAM.")
        except ValueError:
            errores.append(f"{nombre}: directiva de identidad no interpretable.")
        # El daemon tradicional selecciona su usuario en el XML, incluso sin User=.
        if nombre == "dbus.service" and re.match(
            r'^[-+!:@|]*"?/(?:usr/)?bin/dbus-daemon(?:"|\s|$)', valores.get("ExecStart", "")
        ) and resolver(raiz, "/usr/bin/dbus-daemon").is_file():
            configuracion = resolver(raiz, "/usr/share/dbus-1/system.conf")
            try:
                if not configuracion.is_file():
                    raise ValueError()
                elementos = ElementTree.parse(configuracion).getroot().findall("user")
                if len(elementos) != 1:
                    raise ValueError()
                for elemento in elementos:
                    identidad = (elemento.text or "").strip()
                    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\$?", identidad):
                        raise ValueError()
                    usuarios.add((nombre, identidad))
                notas.append("dbus.service: revisar los includes y activadores D-Bus locales.")
            except (OSError, ValueError, ElementTree.ParseError):
                errores.append("dbus.service: no se pudo verificar el usuario de system.conf.")
    return usuarios, grupos, notas, errores


def conflictos_cuenta(nombre, fila, group):
    """Comprueba la identidad estatica contra la referencia LFS."""
    uid, grupo, _ = USUARIOS[nombre]
    gid = GRUPOS[grupo]
    if fila is not None:
        if int(fila[2]) != uid:
            yield f"{nombre}: UID existente {fila[2]}, LFS requiere {uid}."
        if not re.fullmatch(r"[0-9]{1,10}", fila[3]):
            yield f"{nombre}: GID primario inválido, LFS requiere {gid} ({grupo})."
        elif int(fila[3]) != gid:
            yield f"{nombre}: GID primario existente {int(fila[3])}, LFS requiere {gid} ({grupo})."
        if grupo not in group:
            yield f"{nombre}: falta su grupo privado {grupo} (GID esperado {gid})."
    if grupo in group and int(group[grupo][2]) != gid:
        yield f"{nombre}: grupo privado {grupo} con GID {group[grupo][2]}, LFS requiere {gid}."


def altas(passwd, group, usuarios, grupos):
    """Planea solo las identidades de referencia requeridas y compatibles."""
    pendientes_u, pendientes_g, errores, notas = {}, {}, [], []
    por_uid = {int(fila[2]): nombre for nombre, fila in passwd.items()}
    for unidad, identidad in sorted(usuarios):
        nombre = por_uid.get(int(identidad)) if identidad.isdecimal() else identidad
        if nombre not in passwd and (nombre not in USUARIOS or identidad.isdecimal()):
            errores.append(f"{unidad}: usuario {identidad} ausente, requiere revisión manual.")
            continue
        if nombre not in USUARIOS:
            errores.append(f"{unidad}: usuario {nombre} sin referencia LFS, requiere revisión manual.")
            continue
        fallos = list(conflictos_cuenta(nombre, passwd.get(nombre), group))
        if fallos:
            errores.extend(f"{unidad}: {fallo}" for fallo in fallos)
        elif nombre in passwd:
            notas.append(f"{unidad}: usuario {nombre} presente y conforme.")
        else:
            pendientes_u[nombre] = USUARIOS[nombre]
            notas.append(f"{unidad}: requiere alta de usuario {nombre}.")
    gids = {int(fila[2]) for fila in group.values()}
    for unidad, nombre in sorted(grupos):
        if nombre in group or (nombre.isdecimal() and int(nombre) in gids):
            notas.append(f"{unidad}: grupo {nombre} presente.")
        elif nombre in GRUPOS:
            pendientes_g[nombre] = GRUPOS[nombre]
            notas.append(f"{unidad}: requiere alta de grupo {nombre}.")
        else:
            errores.append(f"{unidad}: grupo {nombre} ausente, requiere revisión manual.")
    for _, grupo, _ in pendientes_u.values():
        if grupo not in group:
            pendientes_g[grupo] = GRUPOS[grupo]
    return pendientes_u, pendientes_g, notas, errores
