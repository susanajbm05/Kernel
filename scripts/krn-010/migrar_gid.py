"""Migra exclusivamente los cuatro GID revisados para KRN-010."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import struct
import subprocess
import sys
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import configurar_lfs as lfs


MIGRACION = {"usb": (14, 100), "input": (16, 24), "kvm": (17, 61), "render": (18, 101)}
RESERVAS = {14: "clock", 16: "adm", 18: "messagebus", 23: "systemd-journal"}
DESTINOS = RESERVAS | {nuevo: nombre for nombre, (_, nuevo) in MIGRACION.items()}
AFECTADOS = set(DESTINOS) | {original for original, _ in MIGRACION.values()}
ACL = {"system.posix_acl_access", "system.posix_acl_default"}
BASES_CONFIG = ("etc", "run", "usr/local/lib", "usr/lib", "lib")
CAMPO_NUMERICO = re.compile(
    r"(?i)\b(?:gid|gidnumber|group|socketgroup|directorygroup|supplementarygroups|"
    r"readwriteonlygroups|allowedgroups|deniedgroups|forcegroup|anongid)"
    r"\s*(?::=|==|!=|\+=|-=|=|:|\s)\s*([^,#;]*)"
)
ACL_TEXTO = re.compile(r'(?:^|[,\s])(?:d:)?(?:g|group):([0-9]+):', re.MULTILINE)


def leer_bases(raiz):
    bases = {nombre: lfs.leer(raiz, nombre) for nombre in lfs.BASES_CUENTAS}
    lfs.exigir(all(bases.values()), "Se requieren las cuatro bases de cuentas existentes.")
    lfs.cuentas(raiz, bases, None, lambda *_: None)
    return bases


def planificar(raiz):
    bases = leer_bases(raiz)
    passwd = lfs.tabla(bases["etc/passwd"], "etc/passwd", 7)
    group = lfs.tabla(bases["etc/group"], "etc/group", 4)
    for nombre, fila in passwd.items():
        lfs.exigir(int(fila[3]) not in AFECTADOS, f"{nombre}: GID primario afectado {int(fila[3])}.")
    por_gid = {int(fila[2]): nombre for nombre, fila in group.items()}
    actual = {nombre: int(group[nombre][2]) for nombre in MIGRACION if nombre in group}
    previo = {nombre: par[0] for nombre, par in MIGRACION.items()}
    final = {nombre: par[1] for nombre, par in MIGRACION.items()}
    lfs.exigir(actual in (previo, final), "Grupos de origen ausentes o GID inesperados; revisar el estado.")
    for gid in AFECTADOS:
        ocupante = por_gid.get(gid)
        lfs.exigir(ocupante is None or actual.get(ocupante) == gid or RESERVAS.get(gid) == ocupante,
                   f"GID {gid} ocupado por {ocupante}.")
    for gid, nombre in RESERVAS.items():
        lfs.exigir(nombre not in group or int(group[nombre][2]) == gid,
                   f"{nombre}: GID reservado esperado {gid}.")
    proyectados = group | {
        nombre: [fila[0], fila[1], str(final[nombre]), fila[3]]
        for nombre, fila in group.items() if nombre in MIGRACION
    }
    errores = [
        *lfs.auditoria.conflictos(passwd, {n: ficha[0] for n, ficha in lfs.auditoria.USUARIOS.items()}, "UID"),
        *lfs.auditoria.conflictos(proyectados, lfs.auditoria.GRUPOS, "GID"),
    ]
    lfs.exigir(not errores, " ".join(errores))
    return bases, {} if actual == final else {"etc/group": replace(
        bases["etc/group"], datos=re.sub(
            rb"(?m)^(usb|input|kvm|render):([^:\n]*):[0-9]+:",
            lambda m: m[1]+b":"+m[2]+b":"+str(final[m[1].decode()]).encode()+b":",
            bases["etc/group"].datos))}


def recorrer(raiz):
    dispositivo = raiz.stat().st_dev
    pendientes = [raiz]
    while pendientes:
        ruta = pendientes.pop()
        estado = ruta.stat() if ruta == raiz else ruta.lstat()
        lfs.exigir(estado.st_dev == dispositivo, "Se detectó otro sistema de archivos durante la inspección.")
        yield ruta, estado
        if stat.S_ISDIR(estado.st_mode):
            pendientes.extend(ruta.iterdir())


def verificar_propiedad(raiz):
    for ruta, estado in recorrer(raiz):
        relativa = "/" + ruta.relative_to(raiz).as_posix()
        lfs.exigir(estado.st_gid not in AFECTADOS, f"GID propietario {estado.st_gid} en {relativa!r}.")
        for atributo in os.listxattr(ruta, follow_symlinks=ruta == raiz):
            if atributo not in ACL:
                lfs.exigir("acl" not in atributo.lower(), f"ACL no interpretable en {relativa!r}.")
                continue
            datos = os.getxattr(ruta, atributo, follow_symlinks=ruta == raiz)
            lfs.exigir(datos[:4] == b"\x02\0\0\0" and (len(datos)-4) % 8 == 0,
                       f"ACL POSIX no interpretable en {relativa!r}.")
            for etiqueta, _, gid in struct.iter_unpack("<HHI", datos[4:]):
                lfs.exigir(etiqueta != 8 or gid not in AFECTADOS, f"ACL con GID {gid} en {relativa!r}.")


def texto_config(raiz, ruta):
    destino = lfs.resolver_lfs(raiz, "/" + ruta.relative_to(raiz).as_posix())
    if destino == raiz / "dev/null":
        return ""
    estado = destino.lstat()
    lfs.exigir(stat.S_ISREG(estado.st_mode) and estado.st_dev == raiz.stat().st_dev
               and estado.st_size <= 8_000_000, f"Configuración no inspeccionable: {ruta.name!r}.")
    return destino.read_text(encoding="utf-8")


def comprobar_reserva(raiz, campos, ubicacion):
    tipo, nombre, ident = campos[:3]
    if tipo == "m":
        lfs.exigir(not ident.isdecimal() or int(ident) not in AFECTADOS,
                   f"Referencia numérica de grupo en {ubicacion}.")
        return
    if tipo == "r":
        intervalo = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", ident)
        lfs.exigir(intervalo, f"Rango sysusers no interpretable en {ubicacion}.")
        inicial, final = map(int, (intervalo[1], intervalo[2] or intervalo[1]))
        lfs.exigir(inicial <= final and not any(inicial <= gid <= final for gid in AFECTADOS),
                   f"Rango sysusers intersecta la migración en {ubicacion}.")
        return
    lfs.exigir(tipo in {"g", "u", "u!"}, f"Directiva sysusers no interpretable en {ubicacion}.")
    if ":" in ident and tipo != "g":
        _, _, ident = ident.partition(":")
        if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*", ident):
            return
    if ident == "-":
        return
    if ident.startswith("/") and "%" not in ident:
        ruta = lfs.resolver_lfs(raiz, ident)
        gid = ruta.lstat().st_gid
    else:
        lfs.exigir(re.fullmatch(r"[0-9]+", ident), f"GID sysusers no interpretable en {ubicacion}.")
        gid = int(ident)
    lfs.exigir(gid not in AFECTADOS or DESTINOS.get(gid) == nombre,
               f"Reserva sysusers incompatible para GID {gid} en {ubicacion}.")
    lfs.exigir(nombre not in MIGRACION or MIGRACION[nombre][1] == gid,
               f"Reserva sysusers incompatible con el destino de {nombre} en {ubicacion}.")


def verificar_configuracion(raiz):
    for base in BASES_CONFIG:
        for familia in ("sysusers.d", "tmpfiles.d", "udev/rules.d", "systemd"):
            relativa = f"{base}/{familia}"
            directorio = lfs.resolver_lfs(raiz, "/" + relativa)
            if not directorio.exists():
                padre, _, nombre = relativa.rpartition("/")
                entrada = lfs.resolver_lfs(raiz, "/" + padre) / nombre
                lfs.exigir(not entrada.is_symlink(), f"Directorio de configuracion no resoluble: /{relativa}.")
                continue
            lfs.exigir(directorio.is_dir(), f"Directorio de configuracion invalido: /{relativa}.")
            for ruta, estado in recorrer(directorio):
                if not (stat.S_ISREG(estado.st_mode) or stat.S_ISLNK(estado.st_mode)):
                    continue
                if ruta.suffix not in {".conf", ".rules", ".service", ".socket", ".mount", ".swap"}:
                    continue
                ubicacion = repr("/" + ruta.relative_to(raiz).as_posix())
                datos = texto_config(raiz, ruta).replace("\\\n", " ")
                for numero, linea in enumerate(datos.splitlines(), 1):
                    linea = linea.strip()
                    if not linea or linea.startswith(("#", ";")):
                        continue
                    lugar = f"{ubicacion}:{numero}"
                    if familia in {"sysusers.d", "tmpfiles.d"}:
                        campos = shlex.split(linea, comments=True)
                        if familia == "sysusers.d":
                            lfs.exigir(len(campos) >= 3, f"Registro sysusers incompleto en {lugar}.")
                            comprobar_reserva(raiz, campos, lugar)
                        elif len(campos) >= 5 and campos[4].isdigit():
                            lfs.exigir(int(campos[4]) not in AFECTADOS, f"GID tmpfiles en {lugar}.")
                    comprobar_referencias(linea, lugar)
    for nombre in ("etc/fstab", "etc/crypttab", "etc/default/useradd", "etc/nsswitch.conf", "etc/subgid",
                   "etc/sudoers", "etc/security/access.conf"):
        ruta = raiz / nombre
        if not os.path.lexists(ruta):
            continue
        for numero, linea in enumerate(texto_config(raiz, ruta).splitlines(), 1):
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            lugar = f"/{nombre}:{numero}"
            comprobar_referencias(linea, lugar)
            if nombre == "etc/subgid":
                campos = linea.split(":")
                lfs.exigir(len(campos) == 3 and all(n.isdecimal() for n in campos[1:]),
                           f"Reserva subgid no interpretable en {lugar}.")
                inicio, longitud = map(int, campos[1:])
                lfs.exigir(not any(inicio <= gid < inicio+longitud for gid in AFECTADOS),
                           f"Reserva subgid intersecta la migración en {lugar}.")
            if nombre == "etc/nsswitch.conf" and linea.split(":", 1)[0] in {"group", "initgroups"}:
                lfs.exigir(set(linea.split(":", 1)[1].split()) <= {"files", "systemd", "compat"}
                           and "compat" not in linea, f"Origen de grupos externo o no interpretable en {lugar}.")


def comprobar_referencias(linea, lugar):
    tokens = [valor for campo in CAMPO_NUMERICO.findall(linea)
              for valor in re.findall(r"(?<![a-zA-Z0-9_.-])[+-]?[0-9]+(?![a-zA-Z0-9_.-])", campo)]
    tokens.extend(ACL_TEXTO.findall(linea))
    tokens.extend(re.findall(r"%#([0-9]+)", linea))
    lfs.exigir(not any(int(valor) in AFECTADOS for valor in tokens), f"Referencia numérica GID en {lugar}.")


def inventario(raiz):
    verificar_propiedad(raiz)
    verificar_configuracion(raiz)


def huella(bases, uuid, identidad, raiz, dispositivo):
    return {"version": 1, "uuid": uuid, "medio": list(identidad[:2]),
            "raiz": str(raiz), "dispositivo": str(dispositivo),
            "migracion": {nombre: list(par) for nombre, par in MIGRACION.items()},
            "bases": {nombre: [hashlib.sha256(a.datos).hexdigest(), a.modo, a.uid, a.gid]
                      for nombre, a in bases.items()}}


def ruta_plan(raiz, ruta):
    lfs.exigir(ruta.is_absolute(), "La ruta del plan debe ser absoluta.")
    padre = ruta.parent.resolve(strict=True)
    estado = padre.stat()
    lfs.exigir(padre != raiz and raiz not in padre.parents and estado.st_dev != raiz.stat().st_dev
               and (estado.st_uid, estado.st_gid) == (0, 0) and stat.S_IMODE(estado.st_mode) == 0o700,
               "Usa un directorio privado root:root 0700 del anfitrión, fuera del volumen LFS.")
    return padre / ruta.name


def cargar_plan(ruta, esperado):
    fd = os.open(ruta, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as archivo:
        estado = os.fstat(archivo.fileno())
        lfs.exigir(stat.S_ISREG(estado.st_mode) and estado.st_nlink == 1 and estado.st_uid == 0
                   and estado.st_gid == 0 and stat.S_IMODE(estado.st_mode) == 0o600
                   and estado.st_size <= 16_384, "Archivo de simulación inseguro.")
        lfs.exigir(json.load(archivo) == esperado, "Las bases o volumen cambiaron; repite el dry-run.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument("--dry-run", action="store_true")
    modo.add_argument("--apply", action="store_true")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--device", type=Path, required=True)
    parser.add_argument("--uuid", type=str.lower, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    lfs.exigir(sys.platform == "linux" and os.geteuid() == 0, "Ejecuta en Linux con sudo.")
    lfs.exigir(args.root.is_absolute() and args.device.is_absolute(), "Usa rutas absolutas.")
    lfs.exigir(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", args.uuid), "UUID inválido.")
    raiz, dispositivo = args.root.resolve(strict=True), args.device.resolve(strict=True)
    modo = "ro" if args.dry_run else "rw"
    inicial = lfs.identidad(raiz, dispositivo, args.uuid, modo, exigir_acl=True)
    salida = ruta_plan(raiz, args.plan)

    def verificar():
        lfs.exigir(lfs.identidad(raiz, dispositivo, args.uuid, modo, exigir_acl=True) == inicial, "Cambió el montaje.")

    notas, conflictos = lfs.verificar_version(raiz, aplicar=args.apply)
    lfs.exigir(not conflictos, " ".join(conflictos))
    for nota in notas:
        print("[VERSION]", nota)
    lfs.verificar_init(raiz)
    bases, cambios = planificar(raiz)
    resumen = huella(bases, args.uuid, inicial, raiz, dispositivo)
    if args.dry_run:
        inventario(raiz)
        verificar()
        lfs.exigir(leer_bases(raiz) == bases, "Las bases cambiaron durante el dry-run.")
        fd = os.open(salida, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as archivo:
            os.fchown(archivo.fileno(), 0, 0)
            os.fchmod(archivo.fileno(), 0o600)
            json.dump(resumen, archivo)
            archivo.flush()
            os.fsync(archivo.fileno())
        print("Plan guardado en el anfitrión. " + ("Solo cambiaría /etc/group." if cambios else "Sin cambios."))
        for nombre, (previo, nuevo) in MIGRACION.items():
            print(f"{nombre}: {previo} -> {nuevo}" if cambios else f"{nombre}: {nuevo}, ya migrado")
        return 0

    cargar_plan(salida, resumen)
    if cambios:
        lfs.exigir(sys.stdin.isatty() and input("Escribe MIGRAR GID " + args.uuid + ": ")
                   == "MIGRAR GID " + args.uuid, "Confirmación incorrecta.")
    descriptor = os.open(raiz, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        estado = os.fstat(descriptor)
        lfs.exigir((estado.st_dev, estado.st_ino) == inicial[:2], "Descriptor de montaje incorrecto.")
        verificar()
        fijada = Path(f"/proc/self/fd/{descriptor}")
        lfs.verificar_version(fijada)
        lfs.verificar_init(fijada)
        inventario(fijada)
        verificar()
        lfs.exigir(planificar(fijada) == (bases, cambios), "El plan cambió; repite el dry-run.")
        if not cambios:
            print("Sin cambios; los GID ya están migrados.")
            return 0
        signal.signal(signal.SIGTERM, lfs.interrumpir)

        def resultado():
            posteriores, pendientes = planificar(fijada)
            lfs.exigir(not pendientes and posteriores == (bases | cambios), "El resultado difiere del plan.")

        lfs.aplicar(fijada, bases, cambios, None, args.uuid, verificar, resultado,
                    respaldar_todo=True, preservar_metadatos_respaldo=True)
        print("Migración verificada. Las altas quedan a cargo de --service-accounts.")
        return 0
    finally:
        os.close(descriptor)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (lfs.Bloqueo, OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        print(f"[BLOQUEADO] {error}", file=sys.stderr)
        sys.exit(2)
