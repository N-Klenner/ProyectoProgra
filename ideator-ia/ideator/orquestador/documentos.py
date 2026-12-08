"""Revisión de lo que va a llegar a los .md (T137, error 9 de la corrida de la lavandería).

En los tres .md de la corrida quedaron, sin que nada avisara:
- 81 supuestos, muchos repetidos con otras palabras («Logs de error» y «Logs de error archivo»);
- supuestos sobre columnas que ya no existían (`cancelado`, `total_pagar`);
- supuestos que decían otra cosa que una respuesta del equipo (historial visible al vecino frente a P-015; logs
  «a stdout» frente a P-018), y la sección 0 decía que la sección 15 gana sobre lo anterior;
- montos escritos «$8750» y «$8.750»;
- estados «Pendiente» y «PENDING» aunque la tabla solo permite «pedido», «retirado»…;
- un registro público (sin sesión) que crea vecinos o empleados;
- el comando `uvicorn main:app` con el archivo en `backend/app/main.py`;
- un «servicio georreferenciado» que no está en las integraciones.

Aquí se revisa todo eso con reglas de forma, sin depender del rubro: los hallazgos se muestran como advertencias en
la Revisión (y la auditoría final los recibe), y al generar los documentos los supuestos van sin repetidos, sin los
que nombran columnas que no existen y con la referencia a la respuesta del equipo que trata lo mismo.
"""

from __future__ import annotations

import re

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador.respaldo import _palabras_con_contenido, normalizar

Hallazgo = tuple[str, str]

_RESPUESTAS_AUTOMATICAS = ("Se cerró sola", "Sin respuesta al generar", "Ya no aplica", "Retirada")


def _raiz(palabra: str) -> str:
    return palabra[:5] if len(palabra) > 5 else palabra.rstrip("s")


def _raices(texto: str) -> set[str]:
    return {_raiz(p) for p in _palabras_con_contenido(normalizar(texto or ""))}


def _parecido(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ---------------------------------------------------------------------------
# Supuestos
# ---------------------------------------------------------------------------

REPETIDO = 0.6


def _clave_supuesto(texto: str) -> set[str]:
    cuerpo = texto.split(":", 1)[1] if ":" in texto[:60] else texto  # «Logs de error: Se asume…» compara el cuerpo
    return _raices(cuerpo) or _raices(texto)


def mismo_texto(a: str, b: str) -> bool:
    """T180: el mismo texto salvo mayúsculas, espacios y puntuación."""
    return re.sub(r"\W+", " ", (a or "").lower()).strip() == re.sub(r"\W+", " ", (b or "").lower()).strip()


def mismo_supuesto(a: str, b: str) -> bool:
    """T180: dos supuestos que dicen lo mismo con otras palabras (el criterio de `sin_repetidos`)."""
    return _parecido(_clave_supuesto(a), _clave_supuesto(b)) >= REPETIDO


def sin_repetidos(textos: list[str]) -> list[str]:
    """Quita los supuestos que dicen lo mismo que uno anterior, aunque con otras palabras (se queda el más reciente,
    que es el que refleja lo último que se decidió)."""
    salida: list[str] = []
    claves: list[set[str]] = []
    for texto in reversed(textos):
        clave = _clave_supuesto(texto)
        if any(_parecido(clave, otra) >= REPETIDO for otra in claves):
            continue
        claves.append(clave)
        salida.append(texto)
    return list(reversed(salida))


_MENCION_COLUMNA = re.compile(
    r"\b(?:campo|columna|atributo|tabla|entidad)\s+[`'\"«]([A-Za-z_][A-Za-z0-9_]*)[`'\"»]", re.IGNORECASE
)


def nombres_del_modelo(proyecto: Proyecto) -> set[str]:
    datos = proyecto.artefacto(Etapa.DATOS)
    return {e.nombre.lower() for e in datos.entidades} | {a.nombre.lower() for e in datos.entidades for a in e.atributos}


def columnas_que_no_existen(texto: str, modelo: set[str]) -> list[str]:
    if not modelo:
        return []
    return [n for n in _MENCION_COLUMNA.findall(texto or "") if n.lower() not in modelo]


def respuestas_del_equipo(proyecto: Proyecto) -> list:
    return [
        p for p in proyecto.preguntas
        if p.estado == EstadoPregunta.RESPONDIDA and (p.respuesta or "").strip()
        and not p.respuesta.startswith(_RESPUESTAS_AUTOMATICAS) and not p.texto.startswith("Contradicción")
    ]


MISMO_TEMA_PALABRAS = 3
MISMO_TEMA_FRACCION = 0.3


def respuestas_del_mismo_tema(texto: str, respuestas: list) -> list[str]:
    """Las respuestas del equipo que tratan lo mismo que un supuesto (comparten varias palabras de la pregunta)."""
    propias = _raices(texto)
    salida = []
    for pregunta in respuestas:
        tema = _raices(pregunta.texto)
        comunes = propias & tema
        if len(comunes) >= MISMO_TEMA_PALABRAS and len(comunes) / max(len(tema), 1) >= MISMO_TEMA_FRACCION:
            salida.append(pregunta.id)
    return salida


# T180: frases que hablan de la conversación y no del producto. En el caso Salud Familiar quedaron en la sección 15
# «Esta entrega cubre solo RF-03 y RF-04, como se pidió» o «en la etapa de requisitos…»: la IA implementadora no
# sabe qué es «esta entrega» y lo lee como una restricción del producto.
_META_CONVERSACION = re.compile(
    r"\bcomo (?:se )?(?:pidio|pediste|pidieron|pidio el (?:usuario|equipo|cliente))\b|\besta entrega\b|"
    r"\ben esta etapa\b|\betapa de (?:requisitos|producto|datos|api|frontend|pruebas|arquitectura|revision)\b|"
    r"\b(?:el|la) (?:usuari[oa]|cliente) (?:pidio|dijo|aclaro|corrigio)\b|\bvale lo nuevo\b|\bmanda (?:esa|esta) respuesta\b"
)


def habla_de_la_conversacion(texto: str) -> bool:
    return bool(_META_CONVERSACION.search(normalizar(texto or "")))


def supuestos_para_documento(proyecto: Proyecto, textos: list[str]) -> list[str]:
    """Los supuestos como van en los .md: sin repetidos, sin los que nombran columnas que ya no existen y sin los
    que hablan de la conversación (T180).

    T180: antes se les agregaba «(Sobre esto respondió el equipo en P-015: si dice otra cosa, manda esa respuesta)».
    Los evaluadores del caso Salud Familiar lo marcaron como el problema principal: la IA implementadora tenía que
    resolver la precedencia sola. Ahora un supuesto que choca con lo decidido es un pendiente (ver vigencia.py) y
    se retira antes de generar; la sección 0 dice que un supuesto nunca anula el cuerpo ni una decisión."""
    modelo = nombres_del_modelo(proyecto)
    salida = []
    for texto in sin_repetidos(textos):
        if columnas_que_no_existen(texto, modelo) or habla_de_la_conversacion(texto):
            continue
        salida.append(texto)
    return salida


def problemas_supuestos(proyecto: Proyecto) -> list[Hallazgo]:
    vigentes = proyecto.supuestos_vigentes()
    textos = [s.texto for s in vigentes]
    salida: list[Hallazgo] = []
    repetidos = len(textos) - len(sin_repetidos(textos))
    if repetidos:
        salida.append(("advertencia", f"Hay {repetidos} supuestos repetidos con otras palabras: en los documentos va uno de cada uno."))
    modelo = nombres_del_modelo(proyecto)
    for s in vigentes:
        faltan = columnas_que_no_existen(s.texto, modelo)
        if faltan:
            salida.append(("advertencia", f"{s.id} habla de {', '.join(f'«{f}»' for f in faltan)}, que ya no está en el modelo de datos: no irá en los documentos."))
    respuestas = respuestas_del_equipo(proyecto)
    for s in vigentes:
        if ids := respuestas_del_mismo_tema(s.texto, respuestas):
            salida.append(("advertencia", f"{s.id} trata lo mismo que {', '.join(ids)}: revisa que no diga otra cosa que la respuesta del equipo."))
    return salida


# ---------------------------------------------------------------------------
# Textos de todas las etapas
# ---------------------------------------------------------------------------


def _textos(valor) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return []


def textos_del_proyecto(proyecto: Proyecto) -> list[str]:
    etapas = [e for e in proyecto.etapas if e != Etapa.REVISION]
    return [t for e in etapas for t in _textos(proyecto.etapas[e].artefacto)] + [s.texto for s in proyecto.supuestos_vigentes()]


_MONTO_SIN_SEPARADOR = re.compile(r"\$\s?\d{4,}(?![\d.,])")
_MONTO_CON_SEPARADOR = re.compile(r"\$\s?\d{1,3}(?:\.\d{3})+(?!\d)")


def problemas_montos(textos: list[str]) -> list[Hallazgo]:
    sin = {m.group(0) for t in textos for m in _MONTO_SIN_SEPARADOR.finditer(t)}
    con = {m.group(0) for t in textos for m in _MONTO_CON_SEPARADOR.finditer(t)}
    if sin and con:
        return [("advertencia", f"Los montos aparecen escritos de dos formas («{sorted(sin)[0]}» y «{sorted(con)[0]}»): usa una sola en todas las etapas.")]
    return []


_VENTANA_ESTADO = re.compile(r"\bestado\b((?:[^.\n]|\.(?=\S)|\.(?= ?')){0,80})", re.IGNORECASE)
_ENTRE_COMILLAS = re.compile(r"['\"«]([A-Za-zÁÉÍÓÚáéíóúñÑ_]{3,})['\"»]")
_MAYUSCULAS = re.compile(r"\b([A-Z]{4,})\b")


def problemas_estados(proyecto: Proyecto, textos: list[str]) -> list[Hallazgo]:
    """Un valor de estado que la tabla no permite («PENDING», «pendiente» con estados «pedido», «retirado»…)."""
    from ideator.orquestador.coherencia import valores_permitidos

    salida: list[Hallazgo] = []
    for entidad in proyecto.artefacto(Etapa.DATOS).entidades:
        for atributo in entidad.atributos:
            if "estado" not in atributo.nombre.lower():
                continue
            permitidos = valores_permitidos(entidad, atributo)
            if not permitidos or len(permitidos) < 3:
                continue
            validos = {normalizar(v) for v in permitidos}
            ajenos: set[str] = set()
            for texto in textos:
                for ventana in _VENTANA_ESTADO.findall(texto):
                    candidatos = _ENTRE_COMILLAS.findall(ventana) + _MAYUSCULAS.findall(ventana)
                    if "(" in ventana and ")" in ventana:
                        lista = ventana[ventana.find("(") + 1 : ventana.find(")")]
                        if lista.count(",") >= 2:
                            candidatos += [p.strip() for p in lista.split(",")]
                    for valor in candidatos:
                        clave = normalizar(valor)
                        if clave and " " not in clave and clave not in validos and clave not in {"ej", "etc", "id"}:
                            ajenos.add(valor)
            if ajenos and len(ajenos) <= 8:
                salida.append((
                    "advertencia",
                    f"Aparecen estados que «{entidad.nombre}.{atributo.nombre}» no permite: {', '.join(sorted(ajenos))}. "
                    f"Los permitidos son {', '.join(sorted(permitidos))}.",
                ))
    return salida


def problemas_registro_publico(proyecto: Proyecto) -> list[Hallazgo]:
    """Un endpoint sin sesión que crea cuentas de más de un tipo de usuario: cualquiera podría crearse una cuenta con
    más permisos (por ejemplo, de personal)."""
    tipos = [u.nombre for u in proyecto.artefacto(Etapa.PRODUCTO).usuarios if u.nombre]
    salida: list[Hallazgo] = []
    for ep in proyecto.artefacto(Etapa.API).endpoints:
        if ep.metodo != "POST" or ep.requiere_autenticacion:
            continue
        texto = normalizar(ep.descripcion)
        nombrados = [t for t in tipos if _raiz(normalizar(t).split()[0]) in {_raiz(p) for p in texto.split()}]
        if len(nombrados) >= 2:
            salida.append((
                "advertencia",
                f"{ep.id} ({ep.metodo} {ep.ruta}) no pide sesión y habla de {' y '.join(nombrados)}: cualquiera podría "
                f"crearse una cuenta de cualquiera de ellos. Indica quién puede crear cada tipo.",
            ))
    return salida


_MODULO = re.compile(r"\b(?:uvicorn|gunicorn|hypercorn)\b[^\n]*?\s([A-Za-z_][\w.]*):([A-Za-z_]\w*)")


def problemas_modulo_del_comando(proyecto: Proyecto) -> list[Hallazgo]:
    """`uvicorn main:app` con el archivo en `backend/app/main.py`: el módulo no calza con la estructura."""
    ar = proyecto.artefacto(Etapa.ARQUITECTURA)
    archivos = {r.ruta.strip().lstrip("./") for r in ar.estructura_repositorio if r.ruta.strip().endswith(".py")}
    salida: list[Hallazgo] = []
    if not archivos:
        return salida
    for servicio in ar.despliegue:
        comando = servicio.comando or ""
        coincidencia = _MODULO.search(comando)
        if not coincidencia or not servicio.imagen.strip().lower().startswith("build"):
            continue
        contexto = servicio.imagen.strip()[5:].strip().strip("./").split("/Dockerfile")[0].rstrip("/")
        modulo = coincidencia.group(1)
        archivo = modulo.replace(".", "/") + ".py"
        esperado = f"{contexto}/{archivo}" if contexto else archivo
        if esperado in archivos:
            continue
        base = archivo.rsplit("/", 1)[-1]
        candidatos = [a for a in archivos if a.endswith("/" + base) or a == base]
        dentro = [a for a in candidatos if not contexto or a.startswith(contexto + "/")]
        if dentro:
            sugerido = dentro[0][len(contexto) + 1 if contexto else 0 : -3].replace("/", ".")
            salida.append((
                "advertencia",
                f"El servicio «{servicio.nombre}» arranca «{modulo}:{coincidencia.group(2)}», pero el archivo está en "
                f"«{dentro[0]}»: desde «{contexto or '.'}» el módulo es «{sugerido}:{coincidencia.group(2)}».",
            ))
    return salida


_SERVICIO_EXTERNO = re.compile(
    r"\b(servicio (?:externo|de terceros|georreferenciad\w*|de geocodific\w*|de mapas)|api externa|geocodific\w*|georreferenci\w*)\b"
)


def problemas_servicios_externos(proyecto: Proyecto) -> list[Hallazgo]:
    if proyecto.artefacto(Etapa.PRODUCTO).integraciones:
        return []
    salida: list[Hallazgo] = []
    for s in proyecto.supuestos_vigentes():
        if m := _SERVICIO_EXTERNO.search(normalizar(s.texto)):
            salida.append((
                "advertencia",
                f"{s.id} usa un «{m.group(0)}» que no está en las integraciones de Producto: o se especifica (cuál, cómo "
                "se accede) o se reemplaza por algo interno.",
            ))
    return salida


def problemas_documentos(proyecto: Proyecto) -> list[Hallazgo]:
    textos = textos_del_proyecto(proyecto)
    return (
        problemas_supuestos(proyecto)
        + problemas_montos(textos)
        + problemas_estados(proyecto, textos)
        + problemas_registro_publico(proyecto)
        + problemas_modulo_del_comando(proyecto)
        + problemas_servicios_externos(proyecto)
    )
