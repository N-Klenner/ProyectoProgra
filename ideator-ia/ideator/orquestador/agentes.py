"""Los tres agentes de ThinkIT (T95): Entrevistador, Constructor y Gestor de pruebas.

Cada agente es la misma clase de llamada a la IA (JSON con esquema fijo, validación y reintentos), pero con
su propio prompt, su propio contexto, lo que puede modificar y, si se configura, su propio modelo:

| Agente            | Cuándo trabaja                                         | Qué escribe                         |
| ----------------- | ------------------------------------------------------ | ----------------------------------- |
| Entrevistador     | Mensaje libre y respuestas en Producto y en la Revisión;| La etapa actual (en Producto, solo  |
|                   | el primer turno al crear el proyecto                    | con la cita del usuario, T65)       |
| Constructor       | Todo en Datos, API, Frontend y Arquitectura (propuesta  | La etapa técnica en la que trabaja; |
|                   | automática al entrar, «Proponer», mensajes y respuestas,| los supuestos técnicos              |
|                   | T108); la auditoría final antes de generar los .md      |                                     |
| Gestor de pruebas | Todo en la etapa Pruebas (mensaje libre y «Proponer»)   | Solo la etapa Pruebas, y solo       |
|                   |                                                        | pruebas con origen verificado (T94) |

No conversan entre ellos con la IA. Cada mensaje entre agentes sería otra llamada al modelo (con LM Studio,
de 30 segundos a varios minutos) y con un contexto de 16 384 tokens no cabrían dos conversaciones. Se
comunican a través del estado del proyecto, que el orquestador les entrega (patrón «pizarra»):

- lo aprobado: el Entrevistador registra las decisiones del equipo; el Constructor y el Gestor parten de ellas;
- la fila de preguntas: cualquiera de los tres deja preguntas para el usuario, que ve una a la vez (T72), y
  la respuesta queda en `preguntas_cerradas` para todos (el Gestor puede citarla como origen de una prueba);
- los pendientes y la cobertura: lo que el código detecta que falta (por ejemplo, un requisito sin prueba de
  borde) le llega al agente de esa etapa como tarea;
- los supuestos: lo técnico que decidió el Constructor queda visible para los demás y para el equipo.
"""

from __future__ import annotations

from ideator.esquemas.comunes import Agente, Etapa

# Etapas técnicas: el Constructor las propone a partir de lo aprobado.
ETAPAS_DEL_CONSTRUCTOR = {Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.ARQUITECTURA}


def agente_de_turno(etapa: Etapa) -> Agente:
    """Quién responde un mensaje libre (o la respuesta a una pregunta) en la etapa.

    T108: cada etapa tiene un dueño. El Entrevistador conversa en Producto y en la Revisión (ahí se
    deciden cosas del cliente); el Constructor, en las etapas técnicas que él mismo propone; el Gestor de
    pruebas, en Pruebas. Antes el Entrevistador atendía también las etapas técnicas.
    """
    if etapa == Etapa.PRUEBAS:
        return Agente.PRUEBAS
    if etapa in ETAPAS_DEL_CONSTRUCTOR:
        return Agente.CONSTRUCTOR
    return Agente.ENTREVISTADOR


def agente_de_propuesta(etapa: Etapa) -> Agente:
    """Quién arma la propuesta completa de la etapa (botón «Proponer»)."""
    return Agente.PRUEBAS if etapa == Etapa.PRUEBAS else Agente.CONSTRUCTOR


# La auditoría final revisa que la especificación alcance para construir el producto: es del Constructor.
AGENTE_AUDITORIA = Agente.CONSTRUCTOR


def reglas(agente: Agente) -> str:
    from ideator.prompts.textos import REGLAS_COMUNES, REGLAS_CONSTRUCTOR, REGLAS_PRUEBAS

    return {Agente.ENTREVISTADOR: REGLAS_COMUNES, Agente.CONSTRUCTOR: REGLAS_CONSTRUCTOR, Agente.PRUEBAS: REGLAS_PRUEBAS}[agente]


def puede_escribir(agente: Agente, etapa_actual: Etapa, destino: Etapa) -> bool:
    """Lo que cada agente puede modificar. El orquestador lo exige en código, no solo en el prompt."""
    if agente == Agente.PRUEBAS:
        return destino == Etapa.PRUEBAS
    if agente == Agente.CONSTRUCTOR:
        return destino == etapa_actual and destino in ETAPAS_DEL_CONSTRUCTOR
    # El Entrevistador escribe la etapa en la que se conversa; en la Revisión, cualquiera (lo que toca las
    # pruebas pasa igual por la verificación de origen del Gestor).
    return etapa_actual == Etapa.REVISION or destino == etapa_actual


# ---------------------------------------------------------------------------
# Contexto de cada agente
# ---------------------------------------------------------------------------


def resumen_pruebas(artefacto: dict) -> dict:
    """Las pruebas aprobadas en pocas líneas, para las etapas posteriores (Arquitectura no las reescribe:
    solo decide cómo se automatizan). Ahorra miles de tokens en un proyecto real."""
    casos = artefacto.get("casos") or []
    por_tipo: dict[str, int] = {}
    for caso in casos:
        por_tipo[caso.get("tipo", "unitaria")] = por_tipo.get(caso.get("tipo", "unitaria"), 0) + 1
    componentes = sorted({str(c.get("componente")) for c in casos if c.get("componente")})
    return {
        "enfoque": artefacto.get("enfoque"),
        "cantidad": len(casos),
        "por_tipo": por_tipo,
        "componentes_probados": componentes,
        "datos_de_prueba": [d.get("nombre") for d in artefacto.get("datos_prueba") or []],
    }


def _vistazo_aprobadas(aprobadas: dict) -> dict:
    """Lo aprobado recortado a lo que el Gestor de pruebas necesita además de `fuentes_de_pruebas` (que ya
    trae, palabra por palabra, los requisitos, reglas, casos borde, definiciones y respuestas de la API)."""
    salida: dict = {}
    producto = aprobadas.get("producto")
    if producto:
        salida["producto"] = {
            "nombre_producto": producto.get("nombre_producto"),
            "resumen": producto.get("resumen"),
            "usuarios": [{"id": u.get("id"), "nombre": u.get("nombre")} for u in producto.get("usuarios") or []],
            "mvp_incluye": producto.get("mvp_incluye"),
        }
    datos = aprobadas.get("datos")
    if datos:
        salida["datos"] = {
            "entidades": [
                {
                    "nombre": e.get("nombre"),
                    "atributos": [
                        f"{a.get('nombre')} {a.get('tipo')}" + (" PK" if a.get("pk") else "") + (f" FK {a['fk']}" if a.get("fk") else "")
                        for a in e.get("atributos") or []
                    ],
                    "restricciones": e.get("restricciones"),
                }
                for e in datos.get("entidades") or []
            ]
        }
    api = aprobadas.get("api")
    if api:
        salida["api"] = {
            "endpoints": [
                {
                    "id": ep.get("id"), "metodo": ep.get("metodo"), "ruta": ep.get("ruta"), "requisitos": ep.get("requisitos"),
                    "roles": ep.get("roles"), "requiere_autenticacion": ep.get("requiere_autenticacion"),
                }
                for ep in api.get("endpoints") or []
            ]
        }
    frontend = aprobadas.get("frontend")
    if frontend:
        salida["frontend"] = {
            "pantallas": [
                {"id": p.get("id"), "nombre": p.get("nombre"), "estados_especiales": p.get("estados_especiales")}
                for p in frontend.get("pantallas") or []
            ]
        }
    return {k: {c: v for c, v in d.items() if v not in (None, "", [], {})} for k, d in salida.items()}


def recortar_contexto(agente: Agente, etapa: Etapa, contexto: dict, proyecto=None) -> dict:
    """Ajusta el contexto general (`prompts.constructor.contexto_proyecto`) a lo que usa cada agente."""
    contexto = dict(contexto)
    aprobadas = dict(contexto.get("etapas_aprobadas") or {})
    if etapa not in (Etapa.PRUEBAS, Etapa.REVISION) and Etapa.PRUEBAS.value in aprobadas:
        aprobadas[Etapa.PRUEBAS.value] = resumen_pruebas(aprobadas[Etapa.PRUEBAS.value])
    if agente == Agente.PRUEBAS:
        aprobadas = _vistazo_aprobadas(aprobadas)
        contexto.pop("supuestos", None)  # los supuestos no son origen de una prueba
    contexto["etapas_aprobadas"] = aprobadas
    if agente == Agente.CONSTRUCTOR and etapa in ETAPAS_DEL_CONSTRUCTOR and proyecto is not None:
        # T108: lo que el cliente dijo antes, palabra por palabra (ver orquestador/traspaso.py).
        from ideator.orquestador.traspaso import decisiones_del_cliente

        contexto["decisiones_del_cliente"] = decisiones_del_cliente(proyecto, etapa)
    return contexto
