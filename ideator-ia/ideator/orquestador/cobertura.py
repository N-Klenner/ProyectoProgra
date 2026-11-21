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
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ideator.esquemas.comunes import EstadoPregunta, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import cola
from ideator.orquestador.compuertas import checklist


@dataclass(frozen=True)
class PreguntaDeRespaldo:
    campo: str
    texto: str
    motivo: str
    opciones: list[str] = field(default_factory=list)
    orientacion: str | None = None  # T112


# Una por cada campo que exige el checklist de Producto, en el orden de prioridad de la etapa
# (PRIORIDADES_PRODUCTO en prompts/textos.py): primero lo que más cambia el producto y el nombre al final.
# Sin ejemplos de un rubro: hablan de «el producto» y de «una persona», nunca de un dominio.
PREGUNTAS_PRODUCTO: tuple[PreguntaDeRespaldo, ...] = (
    PreguntaDeRespaldo("problema", "¿Qué problema principal quieres resolver con este producto?",
                       "Todo lo demás se decide a partir del problema."),
    PreguntaDeRespaldo("usuarios", "¿Qué tipos de personas van a usar el producto?",
                       "Cada tipo de usuario puede necesitar cosas distintas."),
    PreguntaDeRespaldo("contexto", "¿Dónde y en qué momento ocurre ese problema?",
                       "Ayuda a definir el alcance: lugar, momento y situación de uso."),
    PreguntaDeRespaldo("plataformas", "¿Dónde se va a usar el producto?",
                       "Cambia cómo se construye y cómo se publica.",
                       ["En el celular", "En el navegador web", "En el computador", "En varios"],
                       "Lo habitual es partir con una sola plataforma en la primera versión y sumar otras después, "
                       "porque así se publica antes."),
    PreguntaDeRespaldo("resultados_esperados", "¿Cómo sabrás que el producto está cumpliendo su propósito?",
                       "Sirve para comprobar al final que el producto funciona como esperas.",
                       orientacion="Lo habitual es fijar dos o tres señales simples que se puedan medir, como cuánto "
                       "tarda una persona en lograr lo principal o si lo logra sin ayuda."),
    PreguntaDeRespaldo("mvp_incluye", "¿Qué tiene que poder hacerse sí o sí en la primera versión?",
                       "Define lo mínimo que hay que construir primero.",
                       orientacion="Lo habitual es dejar solo lo necesario para que una persona logre lo principal "
                       "de principio a fin; lo demás puede esperar."),
    PreguntaDeRespaldo("mvp_excluye", "¿Qué queda para más adelante, fuera de la primera versión?",
                       "Deja claro qué no se construye ahora, para que no se agregue por error.",
                       orientacion="Lo habitual es dejar para después lo que no impide lograr lo principal, como "
                       "extras, personalización o reportes."),
    PreguntaDeRespaldo("recorrido_principal", "¿Qué pasos sigue una persona para lograr lo principal?",
                       "Es el camino que el producto tiene que hacer fácil.",
                       orientacion="Lo habitual es contarlo en tres a seis pasos, desde que la persona entra hasta "
                       "que logra lo que buscaba."),
    PreguntaDeRespaldo("requisitos_funcionales", "¿Qué acciones concretas debe permitir el producto?",
                       "Cada acción se convierte en un requisito que se puede comprobar.",
                       orientacion="Lo habitual es escribir cada acción como «la persona puede…», una por línea, "
                       "empezando por las del recorrido principal."),
    PreguntaDeRespaldo("casos_borde", "¿Qué debe pasar cuando algo falla o falta información?",
                       "Evita que el producto quede sin respuesta en situaciones poco comunes.",
                       orientacion="Lo habitual es mostrar un mensaje claro de qué pasó y ofrecer un siguiente paso, "
                       "en vez de dejar la pantalla vacía."),
    PreguntaDeRespaldo("resumen", "¿Cómo describirías el producto en dos o tres frases?",
                       "Es lo primero que leerá quien construya el producto."),
    PreguntaDeRespaldo("nombre_producto", "¿Qué nombre le pondrías al producto, aunque sea provisional?",
                       "Se usa en los documentos y en la app; se puede cambiar después."),
)

TEXTOS_RESPALDO = frozenset(p.texto for p in PREGUNTAS_PRODUCTO)

# Requisito sin criterios de aceptación: se pregunta con el texto del propio requisito (lo escribió el
# usuario), no con un ejemplo inventado.
TEXTO_CRITERIOS = "¿Cómo comprobarías que «{requisito}» funciona bien?"
MOTIVO_CRITERIOS = "Sin una forma de comprobarlo, no se sabe cuándo el requisito está cumplido."
ORIENTACION_CRITERIOS = (
    "Lo habitual es describir qué haces y qué deberías ver, en la forma «si hago esto, veo aquello»."
)
LARGO_MAXIMO_REQUISITO = 70

# T117: una fuente externa sin «cómo se obtienen sus datos». Se pregunta con el nombre que dio el usuario.
TEXTO_ACCESO_FUENTE = "¿Cómo se obtienen los datos de «{nombre}»?"
MOTIVO_ACCESO = "Sin saber cómo se consiguen, no se puede construir la conexión."
OPCIONES_ACCESO = ["Tiene una API oficial", "Hay un archivo público", "Hay que leer su sitio web", "Aún no lo sé"]
ORIENTACION_ACCESO = (
    "Lo habitual es usar una API oficial si existe, después un archivo público y, solo si no hay otra forma, leer "
    "el sitio con permiso. Si todavía no se sabe, se parte con datos de ejemplo y se conecta después."
)


def _vacio(valor) -> bool:
    return valor in (None, "", [], {})


def _ya_preguntado(proyecto: Proyecto, campo: str, texto: str, segunda_vuelta: bool = False) -> bool:
    """Si en Producto ya hubo una pregunta sobre el campo (de la IA o de respaldo), abierta o cerrada.

    En la segunda vuelta (T113) solo cuenta la pregunta del programa misma, o una de la IA sobre el campo
    que sigue abierta."""
    clave = " ".join(texto.lower().split())
    for p in proyecto.preguntas:
        if p.etapa != Etapa.PRODUCTO or p.origen != "ia":
            continue
        if " ".join(p.texto.lower().split()) == clave:
            return True
        if (p.campo_afectado or "").strip() == campo:
            if p.estado == EstadoPregunta.ABIERTA and segunda_vuelta:
                return True
            if p.estado != EstadoPregunta.ABIERTA and not segunda_vuelta:
                return True
    return False


def _resumen_requisito(descripcion: str) -> str:
    texto = " ".join(descripcion.split()).rstrip(".")
    return texto if len(texto) <= LARGO_MAXIMO_REQUISITO else texto[: LARGO_MAXIMO_REQUISITO - 1].rstrip() + "…"


def siguiente_pregunta(proyecto: Proyecto) -> PreguntaDeRespaldo | None:
    """La pregunta para la primera falta del checklist de Producto que todavía no se preguntó, o None."""
    if not checklist(proyecto, Etapa.PRODUCTO):
        return None
    artefacto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    for segunda_vuelta in (False, True):
        for candidata in PREGUNTAS_PRODUCTO:
            if _vacio(artefacto.get(candidata.campo)) and not _ya_preguntado(
                proyecto, candidata.campo, candidata.texto, segunda_vuelta
            ):
                return candidata
    for integracion in artefacto.get("integraciones") or []:
        if not isinstance(integracion, dict) or str(integracion.get("acceso") or "").strip():
            continue
        nombre = str(integracion.get("nombre") or "").strip()
        if not nombre:
            continue
        texto = TEXTO_ACCESO_FUENTE.format(nombre=_resumen_requisito(nombre))
        if not _ya_preguntado(proyecto, f"integraciones.{nombre}", texto):
            return PreguntaDeRespaldo(
                f"integraciones.{nombre}", texto, MOTIVO_ACCESO, list(OPCIONES_ACCESO), ORIENTACION_ACCESO
            )
    for requisito in artefacto.get("requisitos_funcionales") or []:
        if not isinstance(requisito, dict) or requisito.get("criterios_aceptacion"):
            continue
        descripcion = str(requisito.get("descripcion") or requisito.get("id") or "").strip()
        if not descripcion:
            continue
        campo = f"requisitos_funcionales.{requisito.get('id') or descripcion}"
        texto = TEXTO_CRITERIOS.format(requisito=_resumen_requisito(descripcion))
        if not _ya_preguntado(proyecto, campo, texto):
            return PreguntaDeRespaldo(campo, texto, MOTIVO_CRITERIOS, orientacion=ORIENTACION_CRITERIOS)
    return None


def es_de_respaldo(pregunta: Pregunta) -> bool:
    """Si la pregunta la agregó el programa por cobertura (y no la IA)."""
    if pregunta.texto in TEXTOS_RESPALDO:
        return True
    inicio, _, fin = TEXTO_CRITERIOS.partition("{requisito}")
    inicio_acceso, _, fin_acceso = TEXTO_ACCESO_FUENTE.partition("{nombre}")
    return (pregunta.texto.startswith(inicio) and pregunta.texto.endswith(fin)) or (
        pregunta.texto.startswith(inicio_acceso) and pregunta.texto.endswith(fin_acceso)
    )


def completar_fila(proyecto: Proyecto, etapa: Etapa) -> Pregunta | None:
    """Si la fila de Producto quedó vacía y falta algo, agrega la pregunta de respaldo. Devuelve la nueva."""
    if etapa != Etapa.PRODUCTO or cola.fila(proyecto, etapa):
        return None
    candidata = siguiente_pregunta(proyecto)
    if candidata is None:
        return None
    pregunta = proyecto.agregar_pregunta(
        etapa=etapa,
        texto=candidata.texto,
        opciones=list(candidata.opciones),
        bloqueante=False,
        campo_afectado=candidata.campo,
        motivo=candidata.motivo,
        sugerencia=candidata.orientacion,
    )
    proyecto.registrar("pregunta_de_cobertura", f"{pregunta.id}: falta {candidata.campo}", etapa)
    return pregunta
