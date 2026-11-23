"""T137 (error 10): lo que una pantalla muestra tiene que poder leerse de la API.

Caso real (Lavandería Burbuja, 22-11): el panel de la dueña mostraba «Lista de empleados activos/inactivos» y el
«precio actual», pero la API solo tenía endpoints para crear o cambiar empleados y para cambiar el precio. Ningún GET
los entregaba, y la coherencia no lo notaba porque solo revisaba que los endpoints citados existieran.

Dos reglas, sin palabras de un rubro:

1. Una pantalla que LISTA algo («Lista de X», «Tabla de X», «Historial de X») necesita un GET que entregue varios X
   (una ruta que no termina en un identificador ni en «me»).
2. Una pantalla que CAMBIA algo con PUT o PATCH necesita un GET que entregue ese algo: antes de cambiar un valor hay
   que poder mostrar el actual. Es error si la pantalla dice que lo muestra («actual», «vigente», «ver», «muestra»,
   «indicador»); si no lo dice, es advertencia (por ejemplo, cambiar la contraseña no exige leerla).

X se reconoce por el nombre de una entidad del modelo de datos o por un tipo de usuario de Producto (los usuarios
suelen guardarse en una sola tabla de cuentas: «empleados» se busca en ella).
"""

from __future__ import annotations

import re
import unicodedata

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos, ArtefactoFrontend, ArtefactoProducto, Endpoint

# Lo que anuncia una lista en la descripción de una pantalla.
_LISTA = re.compile(
    r"\b(?:lista|listado|tabla|historial|catalogo|grilla|registro)\s+(?:de|con)\s+"
    r"(?:(?:los|las|sus|todos|todas|el|la|cada)\s+)*(\w+)",
    re.IGNORECASE,
)
# Lo que anuncia que la pantalla muestra un valor guardado.
_MUESTRA = re.compile(r"\b(?:actual|actuales|vigente|vigentes|ver|muestra|mostrar|indicador|consulta)\b", re.IGNORECASE)
# Últimos tramos de ruta que entregan un solo elemento (o el propio usuario), no una lista.
_UNO_SOLO = {"me", "yo", "perfil", "sesion", "mio", "mia"}
# Nombres habituales de la tabla de cuentas (ver consistencia.ENTIDADES_DE_USUARIO).
_CUENTAS = ("usuar", "user", "cuent", "accou", "perso", "miemb", "membe", "perfi")
# Palabras de 4 letras o menos que no nombran nada.
_MINIMO = 4


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def _raiz(palabra: str) -> str:
    palabra = _plano(palabra)
    return palabra[:5] if len(palabra) > 5 else palabra.rstrip("s")


def _raices(texto: str) -> set[str]:
    return {_raiz(p) for p in re.findall(r"[a-z0-9]+", _plano(texto)) if len(p) >= _MINIMO}


def _tramos(ruta: str) -> list[str]:
    return [t for t in _plano(ruta).strip("/").split("/") if t]


def _raices_de_endpoint(ep: Endpoint) -> set[str]:
    """Lo que toca un endpoint: sus entidades y los tramos fijos de su ruta."""
    raices = set()
    for nombre in ep.entidades:
        raices |= _raices(nombre.replace("_", " "))
    for tramo in _tramos(ep.ruta):
        if not tramo.startswith("{") and not tramo.startswith(":"):
            raices |= _raices(tramo.replace("-", " ").replace("_", " "))
    return raices


def _entrega_varios(ep: Endpoint) -> bool:
    tramos = _tramos(ep.ruta)
    if not tramos:
        return True
    ultimo = tramos[-1]
    return not (ultimo.startswith("{") or ultimo.startswith(":") or ultimo in _UNO_SOLO)


def _entidad_de_cuentas(datos: ArtefactoDatos) -> set[str]:
    for ent in datos.entidades:
        if _raiz(ent.nombre.split("_")[0]) in _CUENTAS:
            return _raices(ent.nombre.replace("_", " "))
    return set()


def _que_nombra(palabra: str, datos: ArtefactoDatos, producto: ArtefactoProducto) -> set[str] | None:
    """Las raíces con que se busca en la API lo que nombra `palabra`, o None si no es una entidad ni un tipo de
    usuario (entonces no se exige nada)."""
    raiz = _raiz(palabra)
    for ent in datos.entidades:
        nombre = _raices(ent.nombre.replace("_", " "))
        if nombre and raiz in nombre and len(nombre) == 1:
            return nombre
    for u in producto.usuarios:
        if raiz in _raices(u.nombre):
            return {raiz} | _entidad_de_cuentas(datos)
    return None


def _lo_dice(pantalla) -> str:
    return " ".join([pantalla.proposito, *pantalla.componentes, *pantalla.estados_especiales])


def problemas_lecturas(
    frontend: ArtefactoFrontend, api: ArtefactoApi, datos: ArtefactoDatos, producto: ArtefactoProducto
) -> list[tuple[str, str]]:
    gets = [ep for ep in api.endpoints if ep.metodo == "GET"]
    por_id = {ep.id: ep for ep in api.endpoints}
    hallazgos: list[tuple[str, str]] = []
    for pa in frontend.pantallas:
        texto = _lo_dice(pa)
        # Regla 1: listas.
        vistos: set[str] = set()
        for m in _LISTA.finditer(_plano(texto)):
            palabra = m.group(1)
            buscadas = _que_nombra(palabra, datos, producto)
            if not buscadas or _raiz(palabra) in vistos:
                continue
            vistos.add(_raiz(palabra))
            if not any(_entrega_varios(ep) and buscadas & _raices_de_endpoint(ep) for ep in gets):
                frase = texto[m.start():m.end()] if len(texto) == len(_plano(texto)) else m.group(0)
                hallazgos.append((
                    "error",
                    f"{pa.id} ({pa.nombre}) muestra «{frase.strip()}», pero ningún endpoint GET entrega esa lista. "
                    f"Agrega uno en API (reabre la etapa API), o saca la lista de la pantalla.",
                ))
        # Regla 2: lo que se cambia hay que poder leerlo.
        for accion in pa.acciones:
            ep = por_id.get(accion.endpoint or "")
            if not ep or ep.metodo not in ("PUT", "PATCH"):
                continue
            tocadas = _raices_de_endpoint(ep)
            if any(tocadas & _raices_de_endpoint(g) for g in gets):
                continue
            dice_que_muestra = bool(_MUESTRA.search(_plano(texto)))
            hallazgos.append((
                "error" if dice_que_muestra else "advertencia",
                f"{pa.id} ({pa.nombre}) cambia datos con {ep.id} ({ep.metodo} {ep.ruta}), pero ningún endpoint GET "
                f"los entrega, así que la pantalla no puede mostrar el valor actual antes de cambiarlo. "
                f"Agrega un GET en API (reabre la etapa API).",
            ))
    return hallazgos


def problemas_api_sin_lectura(api: ArtefactoApi) -> list[tuple[str, str]]:
    """En la etapa API, antes de que haya pantallas: lo que se cambia con PUT o PATCH y nadie puede leer."""
    gets = [ep for ep in api.endpoints if ep.metodo == "GET"]
    hallazgos = []
    for ep in api.endpoints:
        if ep.metodo not in ("PUT", "PATCH"):
            continue
        if any(_raices_de_endpoint(ep) & _raices_de_endpoint(g) for g in gets):
            continue
        hallazgos.append((
            "advertencia",
            f"{ep.id} ({ep.metodo} {ep.ruta}) cambia datos que ningún endpoint GET entrega: una pantalla no podrá "
            f"mostrar el valor actual. Si se tienen que ver, agrega un GET.",
        ))
    return hallazgos
