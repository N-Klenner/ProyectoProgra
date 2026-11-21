"""Cobertura de la etapa Producto: ThinkIT no se queda sin preguntas mientras falte algo (T107).

Pedido de Nico (21-11): el Entrevistador hizo 3 preguntas, dejó la fila vacía y la pantalla decía «no tiene
preguntas pendientes», con 8 campos de Producto sin definir. La IA recibía esos pendientes en el contexto,
pero el programa no la obligaba a preguntarlos: con un modelo chico, simplemente dejaba de preguntar.

Cómo funciona:
- Solo en Producto. Ahí cada campo es una decisión del usuario y se registra con sus palabras (T65), así
  que lo que falta hay que preguntarlo. En las etapas técnicas lo que falta lo completa el Constructor con
  «Proponer» y queda como supuesto; en Pruebas lo cubre el Gestor de pruebas; la Revisión tiene su
  auditoría (T87). Cada etapa sigue su propia lógica y aquí no se cambia.
- Cuando la fila de Producto queda vacía y el checklist de la etapa (`compuertas.checklist`) todavía tiene
  faltas, el programa agrega UNA pregunta para la primera falta, en el orden de prioridad de la etapa. No es
  otra llamada a la IA: no suma tiempo ni tokens.
- Las preguntas son genéricas: salen de los campos que exige el checklist de Producto, no de un caso en
  particular. Sirven igual para una app de reservas, una de inventario o una de cursos. Una prueba verifica
  que haya una pregunta para cada falta posible del checklist, y ninguna para un campo que no exige.
- Cada campo se pregunta como máximo una vez por etapa. Si el usuario ya respondió (o descartó) una
  pregunta sobre ese campo, hecha por la IA o por el programa, no se repite: así no hay loops aunque la
  respuesta no alcance para llenar el campo. Lo que siga faltando queda en «Para aprobar», y el owner
  decide si aprueba igual (T92).

T112: las preguntas de cobertura traen también su orientación («Usar como punto de partida»), igual de
genérica que la pregunta: dice qué se hace habitualmente en cualquier producto, sin rubro ni marcas. Las
que piden algo que solo el usuario sabe (el problema, sus usuarios, el contexto, el resumen y el nombre) no
llevan orientación, igual que en la regla 5 del Entrevistador.

T113. En la prueba de Nico (21-11) Producto terminó con «Falta al menos un requisito funcional» y sin ninguna
pregunta: la IA ya había hecho una pregunta marcada con ese campo, Nico la respondió, y la IA registró la
respuesta en otro campo (el recorrido). Como el campo «ya se había preguntado», la cobertura no lo volvió a
preguntar. Ahora hay dos vueltas:
1. Primero, los campos que nadie preguntó (igual que antes).
2. Después, los campos que la IA preguntó y que siguen vacíos: se hace la pregunta del programa, una sola
   vez. Así ninguna falta del checklist queda sin su pregunta, y tampoco hay loops: la pregunta del
   programa nunca se repite.

T127. En otra prueba de Nico (21-11, Qwen) respondió «Desde el celular» a P-004; el Entrevistador escribió
«Registré que la app se usará solo en celular» y en el mismo turno el programa abrió P-005 «¿Dónde se va a
usar el producto?». No era falta de tokens: eran dos fallas del programa.
1. Lo que la IA dice haber registrado no siempre queda en el campo. Su cita («solo celular») no aparecía tal
   cual en la respuesta («Desde el celular») y el respaldo (T65) descartaba el cambio; otras veces el modelo
   lo guarda en otro campo o no manda el cambio. Ahora, si el usuario respondió una pregunta de un campo de
   texto o de lista de textos y ese campo sigue vacío después del turno, el programa guarda la respuesta
   tal como la escribió el usuario (`registrar_respuesta`). Así no queda vacío algo que se acaba de contestar.
2. La cobertura reconocía el campo de una pregunta de la IA solo si `campo_afectado` venía escrito exacto.
   Con «plataforma», vacío u otro campo, no veía que ya se había preguntado. Ahora el campo se reconoce
   aunque venga en singular, con mayúsculas o con ruta (`campo_de_pregunta`), y si no viene, por las palabras
   de la pregunta y de la respuesta (las mismas pistas genéricas de T126). Además, la pregunta del programa
   de la segunda vuelta (T113) nunca sale en el mismo turno en que el usuario respondió sobre ese campo.

T129. Pedido de Nico (21-11): «¿la IA está guardando respuestas preestablecidas para ciertas preguntas? Debería
ser capaz de formular las preguntas y entender las respuestas». Tenía razón: las preguntas de cobertura eran
plantillas fijas con opciones fijas (en la corrida del taller salió «¿Cómo se obtienen los datos de
WhatsApp?» con «Tiene una API oficial / Hay un archivo público…», cuando WhatsApp se usaba para mandar
avisos), la orientación de respaldo era un texto fijo por campo, y el campo de una pregunta se adivinaba por
palabras clave («celular», «nombre», «cuenta»…). Ahora:
1. El programa solo decide QUÉ falta (`faltas_producto`, del checklist y en el orden de prioridad), nunca
   cómo preguntarlo. Lo siguiente que falta va en el contexto del Entrevistador («siguiente_falta») para que
   lo pregunte con sus palabras en el mismo turno (sin llamadas extra).
2. Si aun así la fila queda vacía, el orquestador hace UNA consulta corta a la IA (`Orquestador._cobertura`)
   con la falta, la idea y las respuestas ya dadas. La IA escribe la pregunta, sus opciones y su orientación,
   o dice qué respuesta anterior ya la contesta (entonces no se pregunta y, si el campo es de texto, se guarda
   esa respuesta). La misma consulta escribe la orientación de las preguntas que la IA dejó sin ella.
3. Si esa consulta falla o vuelve vacía, sale una pregunta de respaldo única para cualquier falta
   («¿Me cuentas …?»), sin opciones ni orientación, para no responder por el usuario.
4. Ya no hay palabras clave para adivinar el campo: vale el `campo_afectado` (con sus variantes de T128) y,
   si no viene, lo entiende la IA en la consulta de cobertura.
Las reglas de T107/T113/T127 siguen: cada falta se pregunta una sola vez, no se insiste después de un «no sé»
y lo recién respondido no se vuelve a preguntar.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ideator.esquemas.artefactos import ArtefactoProducto
from ideator.esquemas.comunes import EstadoPregunta, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import cola
from ideator.orquestador.compuertas import checklist


@dataclass(frozen=True)
class Falta:
    """Un dato mínimo de Producto que todavía no está definido (T129).

    `campo` es el nombre exacto del campo (o «integraciones.<nombre>» / «requisitos_funcionales.<id>»), y
    `que_falta` lo dice en palabras simples. No es una pregunta: la pregunta la escribe la IA con las palabras
    del producto. `que_falta` solo se usa tal cual en la pregunta de respaldo, si la IA no responde."""

    campo: str
    que_falta: str


# Los campos que exige el checklist de Producto, en el orden de prioridad de la etapa (PRIORIDADES_PRODUCTO
# en prompts/textos.py): primero lo que más cambia el producto y el nombre al final. Describen el dato, sin
# rubro, sin opciones y sin una respuesta sugerida.
CAMPOS_COBERTURA: tuple[tuple[str, str], ...] = (
    ("problema", "qué problema principal quieres resolver con el producto"),
    ("usuarios", "qué tipos de personas usarán el producto y si alguno necesita cuenta"),
    ("contexto", "dónde y en qué momento ocurre el problema"),
    ("plataformas", "dónde se usará el producto"),
    ("resultados_esperados", "cómo sabrás que el producto cumple su propósito"),
    ("mvp_incluye", "qué debe poder hacerse sí o sí en la primera versión"),
    ("mvp_excluye", "qué queda fuera de la primera versión"),
    ("recorrido_principal", "qué pasos sigue una persona para lograr lo principal"),
    ("requisitos_funcionales", "qué acciones concretas debe permitir el producto"),
    ("casos_borde", "qué debe pasar cuando algo falla, falta o no está permitido"),
    ("resumen", "cómo describirías el producto en dos a cuatro frases"),
    ("nombre_producto", "qué nombre le pondrías al producto, aunque sea provisional"),
)

# T129: la pregunta de respaldo, igual para cualquier falta. Solo se usa si la consulta a la IA falla o no
# trae una pregunta: sin opciones ni orientación, para no responder por el usuario.
TEXTO_RESPALDO = "¿Me cuentas {que_falta}?"
MOTIVO_RESPALDO = "Es uno de los datos mínimos para definir el producto."
LARGO_MAXIMO_REQUISITO = 70


def _vacio(valor) -> bool:
    return valor in (None, "", [], {})


def _resumen_requisito(descripcion: str) -> str:
    texto = " ".join(descripcion.split()).rstrip(".")
    return texto if len(texto) <= LARGO_MAXIMO_REQUISITO else texto[: LARGO_MAXIMO_REQUISITO - 1].rstrip() + "…"


def _campo_de_auditoria(evento) -> str | None:
    """El campo de una entrada de cobertura de la auditoría («P-005: falta plataformas» o
    «plataformas: ya respondida en P-004»)."""
    if evento.accion == "pregunta_de_cobertura":
        _, separador, campo = evento.detalle.partition(": falta ")
        return campo.strip() if separador else None
    if evento.accion == "cobertura_ya_respondida":
        campo, separador, _ = evento.detalle.rpartition(": ya respondida en ")
        return campo.strip() if separador else None
    return None


def campos_cubiertos(proyecto: Proyecto) -> set[str]:
    """Las faltas que la cobertura ya atendió: preguntó (una sola vez) o la IA dijo que ya estaban respondidas."""
    return {
        campo for evento in proyecto.auditoria
        if evento.etapa == Etapa.PRODUCTO and (campo := _campo_de_auditoria(evento))
    }


def ids_de_cobertura(proyecto: Proyecto) -> set[str]:
    return {
        evento.detalle.split(":", 1)[0].strip().upper()
        for evento in proyecto.auditoria
        if evento.accion == "pregunta_de_cobertura" and evento.etapa == Etapa.PRODUCTO
    }


def _ya_preguntado(
    proyecto: Proyecto, campo: str, segunda_vuelta: bool = False, recien: str | None = None,
    abiertas_cuentan: bool = False, cubiertos: set[str] | None = None,
) -> bool:
    """Si en Producto ya hubo una pregunta sobre el campo, abierta o cerrada.

    La cobertura pregunta cada falta una sola vez (T107). En la segunda vuelta (T113) solo cuenta una pregunta
    de la IA sobre el campo que sigue abierta, o (T127) la que el usuario acaba de responder en este turno
    (`recien`), o una respondida con «no sé». Con `abiertas_cuentan` (para el contexto de la IA, T129), una
    pregunta abierta sobre el campo cuenta en las dos vueltas."""
    if campo in (campos_cubiertos(proyecto) if cubiertos is None else cubiertos):
        return True
    for p in proyecto.preguntas:
        if p.etapa != Etapa.PRODUCTO or p.origen != "ia":
            continue
        sobre_el_campo = (p.campo_afectado or "").strip() == campo or (
            "." not in campo and campo_de_producto(p.campo_afectado) == campo  # T127
        )
        if not sobre_el_campo:
            continue
        if p.estado == EstadoPregunta.ABIERTA and (segunda_vuelta or abiertas_cuentan):
            return True
        if p.estado != EstadoPregunta.ABIERTA and not segunda_vuelta:
            return True
        if segunda_vuelta and recien and p.id.upper() == recien.upper():
            return True
        if segunda_vuelta and p.estado == EstadoPregunta.RESPONDIDA and _no_decide(p.respuesta or ""):
            # T127: respondió «no sé» o «lo veo después»: no se le insiste. Queda pendiente.
            return True
    return False


def faltas_producto(proyecto: Proyecto) -> list[Falta]:
    """Todo lo que le falta al checklist de Producto, en orden de prioridad (sin mirar qué se preguntó)."""
    if not checklist(proyecto, Etapa.PRODUCTO):
        return []
    artefacto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    faltas = [Falta(campo, texto) for campo, texto in CAMPOS_COBERTURA if _vacio(artefacto.get(campo))]
    for integracion in artefacto.get("integraciones") or []:
        if not isinstance(integracion, dict) or str(integracion.get("acceso") or "").strip():
            continue
        nombre = str(integracion.get("nombre") or "").strip()
        if nombre:
            faltas.append(Falta(f"integraciones.{nombre}", f"cómo se conectará el producto con «{_resumen_requisito(nombre)}»"))
    for requisito in artefacto.get("requisitos_funcionales") or []:
        if not isinstance(requisito, dict) or requisito.get("criterios_aceptacion"):
            continue
        descripcion = str(requisito.get("descripcion") or requisito.get("id") or "").strip()
        if descripcion:
            faltas.append(Falta(
                f"requisitos_funcionales.{requisito.get('id') or descripcion}",
                f"cómo comprobarías que «{_resumen_requisito(descripcion)}» funciona bien",
            ))
    return faltas


def siguiente_falta(proyecto: Proyecto, recien: str | None = None, abiertas_cuentan: bool = False) -> Falta | None:
    """La primera falta del checklist de Producto que todavía no se preguntó, o None.

    Primero las que nadie preguntó; después (T113) las que la IA preguntó y siguen vacías. Los criterios de
    los requisitos y el acceso a las integraciones, una sola vuelta. `recien` es la pregunta que el usuario
    respondió en este turno (T127)."""
    faltas = faltas_producto(proyecto)
    cubiertos = campos_cubiertos(proyecto)
    for segunda_vuelta in (False, True):
        for falta in faltas:
            if segunda_vuelta and "." in falta.campo:
                continue
            if not _ya_preguntado(proyecto, falta.campo, segunda_vuelta, recien, abiertas_cuentan, cubiertos):
                return falta
    return None


def falta_para_la_ia(proyecto: Proyecto) -> dict | None:
    """T129: lo siguiente que falta, para el contexto del Entrevistador: la IA lo pregunta con sus palabras."""
    if cola.cupo(proyecto, Etapa.PRODUCTO) <= 0:
        return None
    falta = siguiente_falta(proyecto, abiertas_cuentan=True)
    return {"campo": falta.campo, "que_falta": falta.que_falta} if falta else None


def es_de_respaldo(pregunta: Pregunta, proyecto: Proyecto) -> bool:
    """Si la pregunta la agregó la cobertura (formulada por la IA en la consulta extra o la de respaldo)."""
    return pregunta.id.upper() in ids_de_cobertura(proyecto)


def texto_de_respaldo(falta: Falta) -> str:
    return TEXTO_RESPALDO.format(que_falta=falta.que_falta)


def agregar_pregunta(
    proyecto: Proyecto, falta: Falta, texto: str | None = None, opciones: list[str] | None = None,
    motivo: str | None = None, sugerencia: str | None = None,
) -> Pregunta:
    """Agrega la pregunta de cobertura de `falta`: la que formuló la IA o, sin texto, la de respaldo. El campo
    siempre es el de la falta, aunque la IA haya escrito otro: así no se vuelve a preguntar."""
    de_la_ia = bool((texto or "").strip())
    pregunta = proyecto.agregar_pregunta(
        etapa=Etapa.PRODUCTO,
        texto=texto.strip() if de_la_ia else texto_de_respaldo(falta),
        opciones=list(opciones or []) if de_la_ia else [],
        bloqueante=False,
        campo_afectado=falta.campo,
        motivo=(motivo or "").strip() or MOTIVO_RESPALDO,
        sugerencia=((sugerencia or "").strip() or None) if de_la_ia else None,
    )
    proyecto.registrar("pregunta_de_cobertura", f"{pregunta.id}: falta {falta.campo}", Etapa.PRODUCTO)
    return pregunta


def marcar_ya_respondida(proyecto: Proyecto, falta: Falta, pregunta: Pregunta) -> str | None:
    """T129: la IA dijo que una respuesta anterior ya contesta la falta. No se pregunta otra vez; si el campo es
    de texto, se guarda esa respuesta (son palabras del usuario). Devuelve el campo guardado, o None."""
    proyecto.registrar("cobertura_ya_respondida", f"{falta.campo}: ya respondida en {pregunta.id}", Etapa.PRODUCTO)
    if "." in falta.campo:
        return None
    return registrar_respuesta(proyecto, pregunta, pregunta.respuesta or "", campo=falta.campo)


def preguntas_respondidas(proyecto: Proyecto, maximo: int = 12) -> list[Pregunta]:
    """Las últimas preguntas de Producto que el usuario respondió con algo que decide (no un «no sé»)."""
    return [
        p for p in proyecto.preguntas
        if p.etapa == Etapa.PRODUCTO and p.estado == EstadoPregunta.RESPONDIDA and (p.respuesta or "").strip()
        and not _no_decide(p.respuesta or "")
    ][-maximo:]


# ---------------------------------------------------------------------------
# T127: el campo de una pregunta y la respuesta que no quedó registrada
# ---------------------------------------------------------------------------

CAMPOS_PRODUCTO = tuple(ArtefactoProducto.model_fields)

# Campos que se pueden llenar con la respuesta tal cual: un texto, o una lista de textos. Los demás
# (usuarios, requisitos, resultados, casos borde...) son objetos con varias partes y los arma la IA.
CAMPOS_TEXTO = frozenset({"nombre_producto", "resumen", "problema", "contexto"})
CAMPOS_LISTA_TEXTO = frozenset(
    {"plataformas", "mvp_incluye", "mvp_excluye", "recorrido_principal", "restricciones", "seguridad", "riesgos"}
)

# Respuestas que no deciden nada: no se guardan como valor del campo (el campo sigue pendiente).
_SIN_DECISION = re.compile(
    r"^\W*(no s[eé]|no lo s[eé]|a[uú]n no( lo)? s[eé]|todav[ií]a no( lo)? s[eé]|no estoy segur[oa]|ni idea|"
    r"da igual|me da igual|cualquiera|lo que (t[uú] )?(digas|recomiendes|sugieras)|no aplica|ninguno|ninguna|"
    r"despu[eé]s lo (veo|vemos|defino)|lo veo despu[eé]s|pasar|omitir)\b",
    re.IGNORECASE,
)


# «Sí», «No, …», «De acuerdo»: responden a la pregunta, pero sin ella no dicen nada. No se guardan solas.
_CONFIRMACION = re.compile(
    r"^\W*(s[ií]|no|ok|okay|vale|claro|correcto|exacto|de acuerdo|as[ií] es|tal cual|dale|perfecto)\b", re.IGNORECASE
)
_POSTERGA = re.compile(
    r"\b(verlo|decidirlo|definirlo|pensarlo|lo (veo|vemos|decido|defino))\b.*\b(m[aá]s adelante|despu[eé]s|luego)\b",
    re.IGNORECASE,
)


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _singular(palabra: str) -> str:
    if palabra.endswith(("ones", "les", "res")):
        return palabra[:-2]
    return palabra[:-1] if palabra.endswith("s") else palabra


_CONECTORES = {"de", "del", "la", "el", "los", "las", "en", "y"}


def _clave(nombre: str) -> str:
    partes = re.split(r"[^a-z0-9]+", _sin_tildes(nombre).lower())
    return "_".join(_singular(p) for p in partes if p and p not in _CONECTORES)


_POR_CLAVE = {_clave(c): c for c in CAMPOS_PRODUCTO}


def campo_de_producto(campo_afectado: str | None) -> str | None:
    """El campo de Producto que nombra `campo_afectado`, aunque venga en singular, con mayúsculas, con tildes
    o con ruta («plataforma», «Plataformas», «producto.plataformas», «requisitos_funcionales[0]»). None si
    no nombra ninguno."""
    texto = re.sub(r"\[.*?\]", "", (campo_afectado or "").strip())
    for parte in texto.split("."):
        parte = parte.strip().rstrip("+")
        if not parte or _clave(parte) == "producto":
            continue
        clave = _clave(parte)
        if clave in _POR_CLAVE:
            return _POR_CLAVE[clave]
        # «nombre» → nombre_producto, «resultados» → resultados_esperados; «mvp» es ambiguo y no cuenta.
        parecidos = [c for k, c in _POR_CLAVE.items() if k.startswith(clave + "_") or clave.startswith(k + "_")]
        return parecidos[0] if len(parecidos) == 1 else None
    return None


def campo_de_pregunta(pregunta: Pregunta) -> str | None:
    """De qué campo de Producto trata una pregunta, según su `campo_afectado` (T127). T129: ya no se adivina
    por las palabras de la pregunta: si no lo nombra, la IA lo entiende en la consulta de cobertura."""
    return campo_de_producto(pregunta.campo_afectado)


def _valor_de_respuesta(campo: str, respuesta: str):
    texto = " ".join((respuesta or "").split())
    if not texto or _SIN_DECISION.search(texto) or _CONFIRMACION.search(texto) or _POSTERGA.search(texto):
        return None
    if campo in CAMPOS_TEXTO:
        return texto[:1000]
    lineas = [" ".join(l.split()).lstrip("-•* ").strip() for l in (respuesta or "").splitlines()]
    elementos = [l for l in lineas if l] if len([l for l in lineas if l]) > 1 else [texto]
    return [e[:300] for e in elementos[:12]]


def _no_decide(texto: str) -> bool:
    texto = " ".join(texto.split())
    return bool(_SIN_DECISION.search(texto) or _POSTERGA.search(texto))


def registrar_respuesta(proyecto: Proyecto, pregunta: Pregunta, respuesta: str, campo: str | None = None) -> str | None:
    """T127: si el usuario respondió una pregunta de Producto sobre un campo de texto (o lista de textos) y
    ese campo sigue vacío después del turno, se guarda la respuesta del usuario tal cual. Devuelve el campo
    guardado, o None.

    El campo es el que nombra `campo_afectado`, o `campo` cuando la IA dijo en la consulta de cobertura que esa
    respuesta ya contesta la falta (T129). Nunca se adivina por palabras clave. Solo si el artefacto no lo tiene
    (nunca pisa lo que registró la IA) y solo si la respuesta decide algo por sí sola: un «sí», un «no», un
    «no sé» o un «lo veo después» no se guardan como valor. Son palabras del usuario, así que cumple el
    respaldo de T65."""
    if pregunta.etapa != Etapa.PRODUCTO or pregunta.origen != "ia":
        return None
    campo = campo or campo_de_pregunta(pregunta)
    if campo not in CAMPOS_TEXTO and campo not in CAMPOS_LISTA_TEXTO:
        return None
    artefacto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    if not _vacio(artefacto.get(campo)):
        return None
    valor = _valor_de_respuesta(campo, respuesta)
    if valor is None:
        return None
    nuevo = dict(artefacto)
    nuevo[campo] = valor
    try:
        ArtefactoProducto.model_validate(nuevo)
    except Exception:  # noqa: BLE001 — si no valida, el campo sigue pendiente como antes
        return None
    proyecto.guardar_artefacto(Etapa.PRODUCTO, nuevo, f"Campos: {campo} (respuesta a {pregunta.id})")
    proyecto.registrar(
        "respuesta_registrada", f"{pregunta.id}: la IA no guardó {campo}; se guardó la respuesta del usuario", Etapa.PRODUCTO
    )
    return campo
