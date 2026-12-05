"""T171: lo que una respuesta del equipo dice que un rol puede hacer, aplicado a los roles de los endpoints.

Caso real (ensayo 3 Salud Familiar, 4-dic): en la API se respondió P-018 «También el colaborador, y también el
titular: los tres pueden cargar y corregir exámenes y recetas, configurar medicamentos y registrar tomas. Lo que solo
pueden hacer titular y administrador es invitar o retirar cuidadores, archivar el perfil y ver la auditoría». La IA
agregó el titular solo a dos endpoints (subir examen y examen a mano). EP-18 a EP-21 y EP-28 a EP-33 siguieron sin
el titular, la Arquitectura lo dejó como «Implementación pendiente en la etapa API» y Pruebas escribió casos que
esperan 403 para el titular (PR-44, PR-109, PR-139, PR-147): el programa no podía cumplir a la vez la respuesta y las
pruebas.

Aquí se lee la respuesta (sin IA): qué roles nombra, qué verbos (cargar, corregir, configurar, registrar, invitar,
retirar, archivar, ver) y sobre qué (exámenes, recetas, medicamentos, tomas, cuidadores, perfil, auditoría). Cada
endpoint que hace eso y ya tiene roles, pero no el rol nombrado, queda como pendiente; al responder en la API se
agrega solo.
"""
from __future__ import annotations

import re
import unicodedata

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos

# Verbo → qué endpoints hace (métodos y, para POST, si va sin acción, con acción o con una acción concreta).
_VERBOS: dict[str, str] = {
    "cargar": "crear", "carga": "crear", "subir": "crear", "sube": "crear", "crear": "crear", "crea": "crear",
    "agregar": "crear", "agrega": "crear", "ingresar": "crear", "ingresa": "crear",
    "registrar": "registrar", "registra": "registrar",
    "corregir": "corregir", "corrige": "corregir", "editar": "corregir", "edita": "corregir", "modificar": "corregir",
    "modifica": "corregir", "actualizar": "corregir", "actualiza": "corregir", "revisar": "corregir", "revisa": "corregir",
    "configurar": "configurar", "configura": "configurar", "gestionar": "configurar", "gestiona": "configurar",
    "administrar": "configurar", "administra": "configurar",
    "confirmar": "confirmar", "confirma": "confirmar",
    "invitar": "invitar", "invita": "invitar",
    "retirar": "retirar", "retira": "retirar", "quitar": "retirar", "quita": "retirar", "eliminar": "retirar",
    "elimina": "retirar", "borrar": "retirar", "borra": "retirar", "descartar": "retirar", "descarta": "retirar",
    "revocar": "retirar", "revoca": "retirar",
    "archivar": "archivar", "archiva": "archivar",
    "ver": "ver", "ve": "ver", "consultar": "ver", "consulta": "ver", "leer": "ver", "descargar": "ver",
    # T178 (ensayo 5): «solo el titular y el administrador invitan o retiran cuidadores» (P-014) no se leía.
    "cargan": "crear", "suben": "crear", "crean": "crear", "agregan": "crear", "ingresan": "crear",
    "registran": "registrar", "corrigen": "corregir", "editan": "corregir", "modifican": "corregir",
    "actualizan": "corregir", "revisan": "corregir", "configuran": "configurar", "gestionan": "configurar",
    "administran": "configurar", "confirman": "confirmar", "invitan": "invitar", "retiran": "retirar",
    "quitan": "retirar", "eliminan": "retirar", "borran": "retirar", "descartan": "retirar", "revocan": "retirar",
    "archivan": "archivar", "ven": "ver", "consultan": "ver", "leen": "ver", "descargan": "ver",
}
# T178: rutas cuyo segmento nombra a las personas del perfil aunque no haya una tabla con ese nombre
# («/perfiles/{id}/miembros/{usuario_id}» guarda en perfil_usuario).
_OBJETOS_DE_PERSONAS = {"miembro", "invitacion", "cuidador", "integrante"}
# T178: «la autorización del titular», «invita a Jorge como titular», «para el titular»: el rol es el complemento,
# no quien hace la acción. Así P-001 y P-005 (crear el perfil «registrando la autorización del titular») pedían
# agregar el titular a EP-06.
_ROL_COMPLEMENTO = r"(?:\b(?:del|de|al|a|para|como|con|sin|por|sobre|hacia)\s+(?:(?:el|la|los|las|un|una|su|sus)\s+)?)"
# Palabras de la respuesta que nombran una cosa con otro nombre que el de la ruta.
_SINONIMOS = {"colaborador": ("miembro",), "cuidador": ("miembro", "invitacion"), "apoyo": ("miembro", "invitacion"), "integrante": ("miembro", "invitacion"),
              "persona": ("miembro", "invitacion"), "examen": ("examen", "documento")}
_ACCIONES_DE_LECTURA = ("lectura", "leer", "reintent")
_RELLENO = {"el", "la", "los", "las", "de", "del", "sus", "su", "y", "o", "e", "u", "a", "al", "un", "una", "unos", "unas",
            "tambien", "ademas", "todos", "todas", "cada", "mismo", "misma", "datos", "nuevos", "nuevas"}


def _sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def _singular(palabra: str) -> str:
    palabra = palabra.strip("-_ ")
    for sufijo, cambio in (("ciones", "cion"), ("siones", "sion"), ("es", ""), ("s", "")):
        if palabra.endswith(sufijo) and len(palabra) - len(sufijo) >= 3:
            candidato = palabra[: -len(sufijo)] + cambio
            if sufijo == "es" and not re.search(r"[rnldzj]$", candidato):
                continue
            return candidato
    return palabra


def _clave_de_rol(rol: str) -> str:
    """«Titular del perfil» → «titular»; «Cuidador colaborador» → «colaborador» (la palabra que lo distingue)."""
    palabras = [p for p in re.findall(r"[a-z]+", _sin_tildes(rol)) if p not in _RELLENO and len(p) > 2]
    propias = [p for p in palabras if p not in {"cuidador", "usuario", "persona", "perfil", "cuenta"}]
    return (propias or palabras or [""])[0]


def _roles_en(frase: str, roles: list[str]) -> set[str]:
    nombrados = set()
    # T178: un rol nombrado después del primer verbo es a quién se le hace la acción («el titular solo puede
    # quitar colaboradores»), no quién la hace.
    primer_verbo = next((m.start() for m in re.finditer(r"[a-z]+", frase) if m.group(0) in _VERBOS), len(frase))
    for rol in roles:
        clave = re.escape(_clave_de_rol(rol))
        for m in re.finditer(rf"\b{clave}(?:es|s)?\b", frase[:primer_verbo]):
            # T178: se descarta la mención que es complemento («del titular»), también con «cuidador» delante.
            antes = frase[: m.start()]
            if re.search(rf"{_ROL_COMPLEMENTO}(?:cuidador(?:es)?\s+)?$", antes):
                continue
            nombrados.add(rol)
            break
    if re.search(r"\b(?:los|las) (?:tres|dos|cuatro)\b|\btodos los roles\b|\bcualquier miembro\b", frase):
        nombrados |= set(roles) if len(nombrados) <= 1 else nombrados
    return nombrados


def _acciones(frase: str) -> list[tuple[str, str]]:
    """[(clase de verbo, cosa en singular)]: «cargar y corregir exámenes y recetas» → 4 pares."""
    pares: list[tuple[str, str]] = []
    palabras = re.findall(r"[a-z]+", frase)
    verbos: list[str] = []
    cosas: list[str] = []

    def cerrar():
        for v in verbos:
            for c in cosas:
                pares.append((v, c))

    anterior = ""
    for palabra in palabras:
        if palabra in _VERBOS:
            if cosas:
                cerrar()
                verbos, cosas = [], []
            verbos.append(_VERBOS[palabra])
        elif verbos and palabra not in _RELLENO and len(palabra) > 2:
            # T178 (ensayo 5): «revocar cualquier resumen del perfil» (P-011) se leía como revocar el perfil y
            # cayó sobre EP-12 (quitar miembro). Lo que va tras «del/de» después de una cosa la describe.
            if not (cosas and anterior in ("del", "de")):
                cosas.append(_singular(palabra))
        anterior = palabra
    if verbos and cosas:
        cerrar()
    return pares


def _entidades(datos: ArtefactoDatos | None, api: ArtefactoApi) -> set[str]:
    nombres = {e.nombre for e in datos.entidades} if datos else set()
    nombres |= {e for ep in api.endpoints for e in ep.entidades}
    fichas = set()
    for nombre in nombres:
        fichas |= {_singular(p) for p in re.split(r"[_\W]+", _sin_tildes(nombre)) if len(p) > 2}
    return fichas


def _objeto_y_accion(ruta: str, fichas: set[str]) -> tuple[str, str]:
    """«/perfiles/{p}/examenes/{e}/reintentar-lectura» → («examen», «reintentar-lectura»)."""
    segmentos = [s for s in ruta.strip("/").split("/") if s and not s.startswith("{") and not s.startswith(":")]
    segmentos = [s for s in segmentos if s not in ("api", "v1", "v2")]
    for posicion in range(len(segmentos) - 1, -1, -1):
        partes = re.split(r"[-_]", _sin_tildes(segmentos[posicion]))
        if _singular(partes[0]) in fichas or _singular(partes[0]) in _OBJETOS_DE_PERSONAS:
            resto = "-".join(partes[1:])
            return _singular(partes[0]), "/".join(([resto] if resto else []) + segmentos[posicion + 1:])
    return "", "/".join(segmentos[-1:])


def _hace(clase: str, metodo: str, accion: str, termina_en_id: bool) -> bool:
    accion = _sin_tildes(accion)
    if clase == "crear":
        return metodo == "POST" and (not accion or any(a in accion for a in _ACCIONES_DE_LECTURA))
    if clase == "registrar":
        return metodo == "POST"
    if clase == "corregir":
        return (metodo in ("PATCH", "PUT") or (metodo == "POST" and any(a in accion for a in ("confirm",) + _ACCIONES_DE_LECTURA))
                or (metodo == "GET" and termina_en_id and not accion))
    if clase == "configurar":
        return metodo in ("PATCH", "PUT", "DELETE") or (metodo == "POST" and "archiv" not in accion) or (metodo == "GET" and termina_en_id and not accion)
    if clase == "confirmar":
        return metodo == "POST" and "confirm" in accion
    if clase == "invitar":
        return metodo == "POST"
    if clase == "retirar":
        return metodo == "DELETE"
    if clase == "archivar":
        return metodo in ("POST", "PATCH", "PUT") and "archiv" in accion
    if clase == "ver":
        return metodo == "GET"
    return False


def permisos_de_respuesta(texto: str, api: ArtefactoApi, datos: ArtefactoDatos | None = None) -> dict[str, set[str]]:
    """{id de endpoint: roles que la respuesta le da y que no tiene}."""
    roles = sorted({r for ep in api.endpoints for r in ep.roles})
    if not texto or len(roles) < 2:
        return {}
    fichas = _entidades(datos, api)
    faltan: dict[str, set[str]] = {}
    for frase in re.split(r"(?<=[.;:!?])\s+|\n", _sin_tildes(texto)):
        # «No puede…», «nunca…»: lo que se niega no se agrega.
        if re.search(r"\bno (?:puede|pueden|podra|podran|debe|deben)\b|\bnunca\b|\bningun", frase):
            continue
        nombrados = _roles_en(frase, roles)
        if not nombrados:
            continue
        for clase, cosa in _acciones(frase):
            objetivos = set(_SINONIMOS.get(cosa, (cosa,)))
            for ep in api.endpoints:
                if not ep.roles:
                    continue
                objeto, accion = _objeto_y_accion(ep.ruta, fichas)
                if objeto not in objetivos:
                    continue
                if objeto == "documento" and cosa == "examen" and clase not in ("crear",):
                    continue
                if not _hace(clase, ep.metodo, accion, ep.ruta.rstrip("/").endswith("}")):
                    continue
                for rol in nombrados - set(ep.roles):
                    faltan.setdefault(ep.id, set()).add(rol)
    return faltan


def permisos_sin_aplicar(preguntas, api: ArtefactoApi, datos: ArtefactoDatos | None = None) -> list[tuple[str, str]]:
    """Hallazgos («error», texto) de las respuestas cuyos permisos no están en los roles de los endpoints."""
    salida: list[tuple[str, str]] = []
    for pregunta in preguntas:
        if not pregunta.respuesta or str(getattr(pregunta.estado, "value", pregunta.estado)) != "respondida":
            continue
        faltan = permisos_de_respuesta(pregunta.respuesta, api, datos)
        por_rol: dict[str, list[str]] = {}
        for ep_id, roles in faltan.items():
            for rol in roles:
                por_rol.setdefault(rol, []).append(ep_id)
        for rol, eps in sorted(por_rol.items()):
            eps = sorted(eps)
            salida.append((
                "error",
                f"{pregunta.id} dice que «{rol}» puede hacer lo de {', '.join(eps)}, pero esos endpoints no lo tienen en "
                f"«roles»: el programa le respondería 403. Escribe «Agrega {rol} a los roles de {', '.join(eps)}».",
            ))
    return salida


def agregar_roles(api_dict: dict, faltan: dict[str, set[str]]) -> list[str]:
    """Agrega los roles que faltan a una copia del artefacto de la API. Devuelve «EP-18 + Titular del perfil»…"""
    hechos = []
    for ep in api_dict.get("endpoints") or []:
        nuevos = sorted(faltan.get(ep.get("id"), set()) - set(ep.get("roles") or []))
        if nuevos:
            ep["roles"] = list(ep.get("roles") or []) + nuevos
            hechos.append(f"{ep['id']} + {', '.join(nuevos)}")
    return hechos


_PEDIDO = re.compile(r"\bagrega(?:r|le)?\b(?P<rol>.+?)\ba (?:los )?roles? de\b(?P<eps>.+)", re.IGNORECASE)


def roles_pedidos(texto: str, api: ArtefactoApi) -> dict[str, set[str]]:
    """«Agrega Titular del perfil a los roles de EP-18, EP-19 y EP-20» → {EP-18: {Titular del perfil}, …}."""
    plano = _sin_tildes(texto)
    coincidencia = _PEDIDO.search(plano)
    if not coincidencia:
        return {}
    roles = sorted({r for ep in api.endpoints for r in ep.roles})
    nombrados = {rol for rol in roles if _sin_tildes(rol) in coincidencia.group("rol")} or _roles_en(coincidencia.group("rol"), roles)
    eps = {f"EP-{int(n):02d}" for n in re.findall(r"\bep-(\d{1,3})\b", coincidencia.group("eps"))}
    existentes = {ep.id for ep in api.endpoints}
    return {ep: set(nombrados) for ep in eps & existentes} if nombrados else {}
