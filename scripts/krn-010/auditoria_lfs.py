"""Inventario estático de identidades para el configurador KRN-010."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import struct
from xml.etree import ElementTree


REFERENCIA = json.loads(Path(__file__).with_name("referencia-lfs.json").read_text(encoding="utf-8"))
GRUPOS = REFERENCIA["grupos"]
USUARIOS = REFERENCIA["cuentas_uid_grupo_hogar"]
RUTAS_UNIDADES = (
    "/etc/systemd/system.control", "/run/systemd/system.control", "/run/systemd/transient",
    "/run/systemd/generator.early", "/etc/systemd/system", "/etc/systemd/system.attached",
    "/run/systemd/system", "/run/systemd/system.attached", "/run/systemd/generator",
    "/usr/local/lib/systemd/system", "/usr/lib/systemd/system", "/lib/systemd/system",
    "/run/systemd/generator.late",
)
CAMPOS_SERVICIO = {"User", "Group", "SupplementaryGroups", "DynamicUser", "PAMName", "ExecStart",
                  "Type", "Sockets"}
ACTIVACION = ("Wants", "Requires", "BindsTo", "Upholds")
EVENTOS = ("OnFailure", "OnSuccess")
# Unidades perpetuas sintetizadas por systemd 261.2 para el gestor del sistema.
UNIDADES_IMPLICITAS = {"-.slice", "system.slice", "init.scope", "-.mount"}
TIPOS_DE_EJECUCION = {"device", "mount", "automount", "swap", "scope"}
CAMPOS_UNIDAD = set(ACTIVACION + EVENTOS) | {"Requisite", "After", "Before", "DefaultDependencies"}
CAMPOS_SOCKET = {"SocketUser", "SocketGroup", "Service", "Accept"}
NOMBRE_UNIDAD = re.compile(r"[a-zA-Z0-9_.@:\\-]{1,255}\.(?:service|socket|timer|path|target|"
                          r"device|mount|automount|swap|slice|scope)")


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
        try:
            (padre / nombre).lstat()
        except FileNotFoundError:
            # Una ruta de carga enlazada pero rota no acredita ausencia.
            padre_base, _, ultima = base.rpartition("/")
            original = resolver(raiz, padre_base) / ultima
            if original.is_symlink() and not padre.is_dir():
                raise OSError("Ruta de carga de systemd no resoluble")
            continue
        return resolver(raiz, f"{base}/{nombre}")
    return None


def unidad_valida(raiz, ruta):
    return ruta is not None and ruta != raiz / "dev/null" and ruta.is_file() and ruta.stat().st_size > 0


def nombres_instalados(raiz, resolver):
    return {entrada.name for base in RUTAS_UNIDADES
            if (ruta := resolver(raiz, base)).is_dir()
            for entrada in ruta.iterdir()
            if entrada.name.endswith((".service", ".socket"))}


def plantilla_unidad(nombre):
    base, tipo = nombre.rsplit(".", 1)
    return base.partition("@")[0] + "@." + tipo if "@" in base else nombre


def instancia_unidad(nombre):
    return nombre.rsplit(".", 1)[0].partition("@")[2]


def con_instancia(nombre, instancia):
    return nombre.replace("@.", f"@{instancia}.") if instancia else nombre


def alias_unidades(raiz, resolver, error_enlace):
    aliases = defaultdict(set)
    vistos = set()
    for base in RUTAS_UNIDADES:
        try:
            ruta = resolver(raiz, base)
            if not ruta.is_dir():
                continue
            for entrada in ruta.iterdir():
                nombre = entrada.name
                if nombre in vistos or not NOMBRE_UNIDAD.fullmatch(nombre):
                    continue
                vistos.add(nombre)
                if not entrada.is_symlink():
                    continue
                try:
                    destino = resolver(raiz, f"{base}/{nombre}")
                except (OSError, error_enlace):
                    continue
                if nombre != destino.name and NOMBRE_UNIDAD.fullmatch(destino.name):
                    if nombre.rsplit(".", 1)[1] == destino.suffix[1:]:
                        aliases[destino.name].add(nombre)
        except (OSError, error_enlace):
            # La lectura de nombres alcanzables reportara los errores pertinentes.
            continue
    return aliases


@dataclass
class GrafoArranque:
    configuraciones: dict
    motivos: dict
    indeterminadas: list
    enmascaradas: set
    implicitas: set
    advertencias: list


def expandir_unidad(valor, nombre):
    completo, _ = nombre.rsplit(".", 1)
    partes = {"i": instancia_unidad(nombre), "n": nombre, "N": completo,
              "p": completo.partition("@")[0], "%": "%"}
    return re.sub(r"%(.)", lambda m: partes.get(m[1], m[0]), valor)


def enlaces_dependencia(raiz, resolver, nombres, error_enlace):
    vistos = set()
    for base in RUTAS_UNIDADES:
        padre = resolver(raiz, base)
        for nombre in nombres:
            for sufijo in ("wants", "requires", "upholds"):
                carpeta = f"{nombre}.{sufijo}"
                if not os.path.lexists(padre / carpeta):
                    continue
                ruta = resolver(raiz, f"{base}/{carpeta}")
                if not ruta.is_dir():
                    raise ValueError(f"/{carpeta}: directorio de dependencias no resoluble")
                for enlace in sorted(ruta.iterdir()):
                    destino = enlace.name
                    clave = sufijo, destino
                    if clave in vistos:
                        continue
                    vistos.add(clave)
                    try:
                        archivo = resolver(raiz, f"{base}/{carpeta}/{destino}")
                        instancia = instancia_unidad(destino)
                        efectivo = archivo_unidad(raiz, resolver, destino)
                        if efectivo is None:
                            efectivo = archivo_unidad(raiz, resolver, plantilla_unidad(destino))
                        nombres_validos = {destino}
                        if efectivo is not None:
                            nombres_validos.add(con_instancia(efectivo.name, instancia))
                        valido = enlace.is_symlink() and (
                            archivo == raiz / "dev/null"
                            or (archivo.is_file() and con_instancia(archivo.name, instancia) in nombres_validos)
                        )
                    except (OSError, error_enlace):
                        valido = False
                    yield sufijo, destino, valido


def unidades_habilitadas(raiz, resolver, error_enlace=RuntimeError):
    """Recorre solo el arranque persistente y conserva las aristas que lo justifican."""
    grafo = GrafoArranque({}, defaultdict(set), [], set(), set(), [])
    aliases = alias_unidades(raiz, resolver, error_enlace)
    pendientes = deque([("default.target", None, "objetivo inicial", False)])
    visitados = set()
    while pendientes:
        nombre, origen, relacion, condicional = pendientes.popleft()
        if not NOMBRE_UNIDAD.fullmatch(nombre) or len(nombre) > 255:
            grafo.indeterminadas.append(f"{origen}: destino no interpretable en {relacion}.")
            continue
        if "@." in nombre and not (relacion == "socket" or
                                   (relacion == "alias" and origen and "@." in origen)):
            grafo.indeterminadas.append(f"{origen}: {nombre} carece de instancia ({relacion}).")
            continue
        visita = nombre, condicional
        arista = origen, relacion, condicional
        if nombre in grafo.configuraciones:
            grafo.motivos[nombre].add(arista)
        if visita in visitados and nombre in grafo.configuraciones:
            continue
        visitados.add(visita)
        if len(visitados) > 4096:
            grafo.indeterminadas.append("Grafo indeterminado: limite de unidades/instancias superado.")
            break
        try:
            archivo, valores, nombres = cargar_unidad(raiz, resolver, nombre, aliases)
            if valor_enmascarado(raiz, archivo):
                grafo.enmascaradas.add(nombre)
                if relacion not in {"Wants", ".wants"}:
                    grafo.indeterminadas.append(f"{origen or 'Arranque'}: {nombre} enmascarada ({relacion}).")
                continue
            if valores is None:
                if (archivo is None and not nombres and relacion == "Wants"
                        and nombre.rsplit(".", 1)[1] not in TIPOS_DE_EJECUCION):
                    grafo.advertencias.append(
                        f"{origen}: {nombre} ausente; Wants= es opcional.")
                else:
                    grafo.indeterminadas.append(f"{origen or 'Arranque'}: {nombre} no se pudo resolver ({relacion}).")
                continue
            if archivo is None:
                grafo.implicitas.add(nombre)
            grafo.configuraciones[nombre] = valores
            grafo.motivos[nombre].add(arista)
            canonico = con_instancia(archivo.name, instancia_unidad(nombre)) if archivo else nombre
            if canonico in nombres and canonico != nombre:
                pendientes.append((canonico, nombre, "alias", condicional))
            # After/Before and Requisite do not request another unit's start.
            for clave in ACTIVACION + EVENTOS:
                for destino in shlex.split(valores.get(clave, "")):
                    pendientes.append((expandir_unidad(destino, canonico), canonico, clave,
                                       condicional or clave in EVENTOS))
            for relacion_enlace, destino, valido in enlaces_dependencia(raiz, resolver, nombres, error_enlace):
                if not valido:
                    grafo.indeterminadas.append(f"{nombre}: enlace .{relacion_enlace}/{destino!r} no resoluble.")
                    continue
                pendientes.append((con_instancia(destino, instancia_unidad(nombre)), nombre,
                                   "." + relacion_enlace, condicional))
            sufijo = nombre.rsplit(".", 1)[1]
            if sufijo == "service" and valores.get("Type") == "dbus":
                pendientes.append(("dbus.socket", nombre, "Type=dbus", condicional))
            for destino in shlex.split(valores.get("Sockets", "")):
                pendientes.append((expandir_unidad(destino, nombre), nombre, "Sockets", condicional))
            if sufijo in {"service", "socket", "timer", "path"}:
                sin_defecto = valores.get("DefaultDependencies", "").lower() in {"no", "off", "false", "0"}
                if not sin_defecto:
                    pendientes.append(("sysinit.target", nombre, "dependencia predeterminada", condicional))
            if sufijo in {"socket", "path", "timer", "automount"}:
                clave = "Service" if sufijo == "socket" else "Unit"
                destino = valores.get(clave)
                prefijo = canonico.rsplit(".", 1)[0]
                acepta = valores.get("Accept", "").lower()
                if sufijo == "socket" and acepta not in {"", "0", "no", "off", "false", "1", "yes", "on", "true"}:
                    raise ValueError("Accept no interpretable")
                if sufijo == "socket" and acepta in {"1", "yes", "on", "true"}:
                    if destino:
                        raise ValueError("Service junto con Accept=yes")
                    destino = prefijo + "@.service"
                if not destino:
                    destino = prefijo + (".mount" if sufijo == "automount" else ".service")
                pendientes.append((expandir_unidad(destino, nombre), nombre, sufijo, True))
        except (OSError, ValueError, error_enlace):
            grafo.indeterminadas.append(f"{nombre}: configuracion o dependencia no interpretable con seguridad.")
    grafo.indeterminadas = list(dict.fromkeys(grafo.indeterminadas))
    grafo.advertencias = list(dict.fromkeys(grafo.advertencias))
    return grafo


def valor_enmascarado(raiz, archivo):
    return archivo == raiz / "dev/null" or (archivo is not None and archivo.is_file()
                                          and archivo.stat().st_size == 0)


def configuracion_unidad(raiz, resolver, nombre):
    archivo, valores, _ = cargar_unidad(raiz, resolver, nombre, {})
    return archivo, valores


def cargar_unidad(raiz, resolver, nombre, aliases):
    canonico = nombre
    cadena = set()
    while canonico not in cadena:
        cadena.add(canonico)
        plantilla = plantilla_unidad(canonico)
        archivo = archivo_unidad(raiz, resolver, canonico)
        if archivo is None and plantilla != canonico:
            archivo = archivo_unidad(raiz, resolver, plantilla)
        if archivo is None and canonico == nombre and nombre in UNIDADES_IMPLICITAS:
            break
        if not unidad_valida(raiz, archivo):
            return archivo, None, (nombre,) if canonico != nombre else ()
        siguiente = con_instancia(archivo.name, instancia_unidad(canonico))
        if siguiente == canonico:
            break
        if instancia_unidad(canonico) and instancia_unidad(canonico) != instancia_unidad(siguiente):
            return archivo, None, ()
        if not NOMBRE_UNIDAD.fullmatch(siguiente) or archivo.suffix != "." + nombre.rsplit(".", 1)[1]:
            return archivo, None, ()
        if archivo_unidad(raiz, resolver, siguiente) is None and siguiente == archivo.name:
            # Un archivo enlazado fuera del directorio de busqueda puede conservar su propio nombre.
            return archivo, None, ()
        canonico = siguiente
    else:
        return archivo, None, ()
    instancia = instancia_unidad(canonico)
    equivalentes = sorted({*cadena, *aliases.get(canonico, ()),
                            *(con_instancia(alias, instancia)
                              for alias in aliases.get(plantilla_unidad(canonico), ()))})
    plantillas = sorted({plantilla_unidad(n) for n in equivalentes})
    nombres = tuple(dict.fromkeys(plantillas + equivalentes))
    tipo = nombre.rsplit(".", 1)[1]
    niveles = [tipo + ".d"]
    prefijos = set()
    for candidato in nombres:
        trozos = candidato.rsplit(".", 1)[0].partition("@")[0].split("-")
        prefijos.update("-".join(trozos[:i]) + f"-.{tipo}.d" for i in range(1, len(trozos)))
    niveles.extend(sorted(prefijos, key=lambda n: (len(n), n)))
    niveles.extend(n + ".d" for n in nombres)
    ajustes = {}
    for nivel in niveles:
        for base in reversed(RUTAS_UNIDADES):
            padre = resolver(raiz, base)
            ruta = resolver(raiz, f"{base}/{nivel}")
            if not ruta.is_dir() and os.path.lexists(padre / nivel):
                return archivo, None, nombres
            if ruta.is_dir():
                for entrada in sorted(ruta.glob("*.conf")):
                    ajustes[entrada.name] = resolver(raiz, f"{base}/{nivel}/{entrada.name}")
    valores = {}
    fragmentos = [archivo] if archivo is not None else []
    fragmentos.extend(ajustes[n] for n in sorted(ajustes))
    for ruta in fragmentos:
        if ruta == raiz / "dev/null":
            continue
        if not ruta.is_file():
            valores = None
            break
        seccion, campos = {
            "service": ("Service", CAMPOS_SERVICIO),
            "socket": ("Socket", CAMPOS_SOCKET),
            "path": ("Path", {"Unit"}),
            "timer": ("Timer", {"Unit"}),
        }.get(tipo, ("", set()))
        for bloque, llaves in (("Unit", CAMPOS_UNIDAD), (seccion, campos)):
            for clave, valor in directivas(ruta, bloque, llaves):
                if (clave in CAMPOS_UNIDAD - {"DefaultDependencies"} or clave == "Sockets"
                        or (clave == "SupplementaryGroups" and valor)):
                    valor = " ".join(filter(None, (valores.get(clave), valor)))
                valores[clave] = valor
    return archivo, valores, nombres


def requisitos(raiz, resolver, passwd, group, grafo):
    usuarios, grupos, notas, errores = set(), set(), [], []
    for nombre, valores in sorted(grafo.configuraciones.items()):
        if not nombre.endswith((".service", ".socket")):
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
                    elementos = [nombre.removesuffix(".service")]
                for identidad in elementos:
                    if "%" in identidad and "@." in nombre:
                        errores.append(f"{nombre}: {clave} indeterminado hasta conocer la instancia.")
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
        if nombre == "systemd-journald.service":
            # Grupo de lectura de los archivos del journal, independiente de Group=.
            grupos.add((nombre, "systemd-journal"))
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


def altas(passwd, group, usuarios, grupos, habilitadas):
    """Planea solo las identidades de referencia requeridas y compatibles."""
    pendientes_u, pendientes_g, errores, notas = {}, {}, [], []
    por_uid = {int(fila[2]): nombre for nombre, fila in passwd.items()}
    for unidad, identidad in sorted(usuarios):
        nombre = por_uid.get(int(identidad)) if identidad.isdecimal() else identidad
        if nombre not in passwd and unidad not in habilitadas:
            notas.append(f"{unidad}: usuario {identidad} ausente; activacion no confirmada, revisar.")
            continue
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
        elif unidad not in habilitadas:
            notas.append(f"{unidad}: grupo {nombre} ausente; activacion no confirmada, revisar.")
        elif nombre in GRUPOS:
            pendientes_g[nombre] = GRUPOS[nombre]
            notas.append(f"{unidad}: requiere alta de grupo {nombre}.")
        else:
            errores.append(f"{unidad}: grupo {nombre} ausente, requiere revisión manual.")
    for _, grupo, _ in pendientes_u.values():
        if grupo not in group:
            pendientes_g[grupo] = GRUPOS[grupo]
    return pendientes_u, pendientes_g, notas, errores


def revisar_dependencias_gid(raiz, resolver, group):
    """Inventario acotado para diagnostico, sin mostrar contenido de archivos."""
    reservas = {gid: nombre for nombre, gid in GRUPOS.items()}
    afectados = {}
    for nombre, fila in group.items():
        gid = int(fila[2])
        esperado = GRUPOS.get(nombre)
        if (gid in reservas and reservas[gid] != nombre) or (esperado is not None and gid != esperado):
            afectados.setdefault(gid, set()).add(nombre)
            if esperado is not None:
                afectados.setdefault(esperado, set()).add(nombre)
            if gid in reservas:
                afectados[gid].add(reservas[gid])
    if not afectados:
        return []
    notas = [
        f"GID {gid}: correccion pendiente; revisar propietarios, ACL, udev y unidades ({', '.join(sorted(nombres))})."
        for gid, nombres in sorted(afectados.items())
    ]
    patrones = {gid: re.compile(r"(?<![a-zA-Z0-9_.-])(?:"
                                + "|".join(map(re.escape, [str(gid), *sorted(nombres)]))
                                + r")(?![a-zA-Z0-9_.-])")
                for gid, nombres in afectados.items()}
    raices = ("etc", "home", "var", "srv", "usr/lib/udev/rules.d", "usr/lib/systemd/system",
              "usr/local/lib/systemd/system")
    dispositivo = raiz.stat().st_dev
    vistos = 0
    hallazgos = Counter()
    incompleto = False

    def anotar(tipo, gid, ruta):
        clave = tipo, gid
        hallazgos[clave] += 1
        if hallazgos[clave] <= 8:
            notas.append(f"GID {gid}: {tipo} en /{ruta.relative_to(raiz).as_posix()}.")

    for base in raices:
        origen = resolver(raiz, base)
        for carpeta, subdirs, archivos in os.walk(origen, followlinks=False):
            padre = Path(carpeta)
            if padre.lstat().st_dev != dispositivo:
                subdirs.clear()
                continue
            subdirs.sort()
            for ruta in [padre, *(padre / nombre for nombre in sorted(archivos))]:
                vistos += 1
                if vistos > 30_000:
                    return notas + ["Inventario GID parcial por limite de recorrido; completar sobre la copia autorizada."]
                try:
                    estado = ruta.lstat()
                    if ruta.is_symlink() or estado.st_dev != dispositivo:
                        continue
                    if estado.st_gid in afectados:
                        anotar("propietario de grupo numerico", estado.st_gid, ruta)
                    if hasattr(os, "getxattr"):
                        for atributo in os.listxattr(ruta, follow_symlinks=False):
                            if atributo not in {"system.posix_acl_access", "system.posix_acl_default"}:
                                continue
                            acl = os.getxattr(ruta, atributo, follow_symlinks=False)
                            for etiqueta, _, gid in struct.iter_unpack("<HHI", acl[4:]):
                                if etiqueta == 8 and gid in afectados:
                                    anotar("ACL POSIX de grupo", gid, ruta)
                    en_udev = ruta.suffix == ".rules" and "rules.d" in ruta.parts and "udev" in ruta.parts
                    en_systemd = "systemd" in ruta.parts and ruta.suffix in {".service", ".socket", ".conf"}
                    if estado.st_size > 256_000 or not ruta.is_file() or not (en_udev or en_systemd):
                        continue
                    for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
                        if linea.lstrip().startswith(("#", ";")):
                            continue
                        expresion = (r'\bGROUP\s*(?::=|=)\s*(.*)' if en_udev else
                                     r'^\s*(?:Group|SocketGroup|SupplementaryGroups)\s*=\s*(.*)')
                        campo = re.search(expresion, linea)
                        if campo:
                            valor = campo[1].split(",", 1)[0] if en_udev else campo[1]
                            for gid, patron in patrones.items():
                                if patron.search(valor):
                                    anotar("referencia udev" if en_udev else "referencia systemd", gid, ruta)
                except (OSError, struct.error):
                    incompleto = True
    if incompleto or any(total > 8 for total in hallazgos.values()):
        notas.append("Hay hallazgos omitidos o inaccesibles; completar el inventario en la copia autorizada.")
    notas.append("El inventario offline es parcial. Revisar todas las rutas y ACL antes de resolver un GID.")
    return notas
