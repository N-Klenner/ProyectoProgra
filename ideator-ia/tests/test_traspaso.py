"""T108: cada agente atiende sus etapas y el Constructor no pierde nada de lo que dijo el cliente.

Pedido de Nico (21-11): el Constructor sigue las mismas reglas que el Entrevistador, adaptadas a que va del
diseño hacia el cliente, y «es imperativo que la comunicación entre entrevistador y constructor sea perfecta,
porque no puede perderse información digerida por el entrevistador».
"""

from __future__ import annotations

import copy
import json
import re

import pytest
from conftest import ARTEFACTOS, completar_hasta

from ideator.esquemas.comunes import Agente, EstadoEtapa, EstadoPregunta, Etapa, Mensaje
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, necesita_propuesta
from ideator.orquestador.orquestador import MENSAJE_PROPUESTA_AUTOMATICA, ErrorIdeator
from ideator.orquestador.traspaso import decisiones_del_cliente
from ideator.prompts.constructor import construir_mensajes, construir_mensajes_preparacion, construir_sistema
from ideator.prompts.textos import REGLAS_COMUNES, REGLAS_CONSTRUCTOR
from ideator.proveedores import ProveedorFalso

# Cosas que el cliente dijo en Producto y que el Entrevistador NO dejó en ningún campo: justo lo que antes
# se perdía al pasar a las etapas técnicas.
DICHO_EN_RESPUESTA = "No quiero guardar datos personales de nadie en el servidor."
DICHO_EN_MENSAJE = "Ah, y todo tiene que funcionar aunque no haya internet por un rato."
DICHO_EN_DATOS = "Guarda solo el último valor, no necesito el historial."


def _equipo() -> dict[Agente, ProveedorFalso]:
    return {agente: ProveedorFalso() for agente in Agente}


def _con_lo_dicho(proyecto: Proyecto) -> Proyecto:
    """Producto aprobado, con una respuesta y un mensaje libre del cliente que no están en ningún campo."""
    p = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Qué datos se guardan de cada persona?")
    p.estado, p.respuesta = EstadoPregunta.RESPONDIDA, DICHO_EN_RESPUESTA
    proyecto.mensajes += [
        Mensaje(rol="usuario", etapa=Etapa.PRODUCTO, contenido=f"Respuesta a {p.id} («{p.texto}»): {DICHO_EN_RESPUESTA}"),
        Mensaje(rol="asistente", etapa=Etapa.PRODUCTO, contenido="Registrado.", agente=Agente.ENTREVISTADOR),
        Mensaje(rol="usuario", etapa=Etapa.PRODUCTO, contenido=DICHO_EN_MENSAJE),
        Mensaje(rol="asistente", etapa=Etapa.PRODUCTO, contenido="Registrado.", agente=Agente.ENTREVISTADOR),
        Mensaje(rol="usuario", etapa=Etapa.PRODUCTO, contenido="asdasdasd"),
        Mensaje(rol="asistente", etapa=Etapa.PRODUCTO, contenido=_no_entendi(), agente=Agente.ENTREVISTADOR),
    ]
    return proyecto


def _no_entendi() -> str:
    from ideator.orquestador.entendimiento import MENSAJE_NO_ENTENDI

    return MENSAJE_NO_ENTENDI


# ---------------------------------------------------------------------------
# Cada etapa con su agente
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("etapa", [Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.ARQUITECTURA])
def test_en_las_etapas_tecnicas_conversa_el_constructor(etapa):
    equipo = _equipo()
    anterior = {Etapa.DATOS: Etapa.PRODUCTO, Etapa.API: Etapa.DATOS, Etapa.FRONTEND: Etapa.API, Etapa.ARQUITECTURA: Etapa.PRUEBAS}[etapa]
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), anterior)
    resultado = Orquestador(proyecto, equipo).turno("Quiero cambiar un detalle")
    assert resultado.agente == Agente.CONSTRUCTOR
    assert not equipo[Agente.ENTREVISTADOR].llamadas and len(equipo[Agente.CONSTRUCTOR].llamadas) == 1
    assert equipo[Agente.CONSTRUCTOR].llamadas[0]["sistema"].startswith("Eres el Constructor de ThinkIT, un arquitecto")


def test_la_respuesta_a_una_pregunta_del_constructor_la_registra_el_constructor():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO)
    equipo[Agente.CONSTRUCTOR].agregar(
        {"mensaje": "Propongo el modelo.", "artefacto": copy.deepcopy(ARTEFACTOS[Etapa.DATOS]),
         "preguntas_nuevas": [{"texto": "¿Guardamos el historial o solo el último valor?", "bloqueante": False}]},
        {"mensaje": "Dejé solo el último valor.", "preguntas_resueltas": ["P-001"]},
    )
    orq = Orquestador(proyecto, equipo)
    pregunta = orq.proponer().preguntas_nuevas[0]
    resultado = orq.responder(pregunta.id, DICHO_EN_DATOS)
    assert resultado.agente == Agente.CONSTRUCTOR
    assert not equipo[Agente.ENTREVISTADOR].llamadas


def test_producto_y_revision_siguen_con_el_entrevistador_y_pruebas_con_el_gestor():
    equipo = _equipo()
    assert Orquestador(Proyecto.nuevo("P", "idea"), equipo).turno("Es para todos").agente == Agente.ENTREVISTADOR
    revision = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.ARQUITECTURA)
    assert Orquestador(revision, equipo).turno("Una cosa más").agente == Agente.ENTREVISTADOR
    pruebas = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.FRONTEND)
    assert Orquestador(pruebas, equipo).turno("Agrega una prueba").agente == Agente.PRUEBAS


# ---------------------------------------------------------------------------
# Mismas reglas que el Entrevistador, adaptadas
# ---------------------------------------------------------------------------


def _numeros(reglas: str) -> list[int]:
    return [int(n) for n in re.findall(r"^(\d+)\. ", reglas, re.M)]


def test_el_constructor_tiene_las_mismas_14_reglas_que_el_entrevistador():
    assert _numeros(REGLAS_CONSTRUCTOR) == _numeros(REGLAS_COMUNES) == list(range(1, 15))
    for seccion in ("PREGUNTAS", "REGISTRO"):
        assert seccion in REGLAS_CONSTRUCTOR and seccion in REGLAS_COMUNES
    # Las mismas piezas que hacen funcionar al Entrevistador: bloqueante con tres condiciones, una pregunta a
    # la vez con cupo, contradicciones con antes y ahora, respaldo con las palabras del cliente.
    for pieza in ('"bloqueante": true SOLO si', "cupo_preguntas_nuevas", "UNA sola pregunta a la vez",
                  '"contradicciones"', '"antes"', '"ahora"', '"respaldo"', '"preguntas_retiradas"', '"supuestos_nuevos"'):
        assert pieza in REGLAS_CONSTRUCTOR, pieza
    # Adaptadas: va del diseño hacia el cliente y parte de todo lo que el cliente ya dijo.
    assert "del diseño hacia el cliente" in REGLAS_CONSTRUCTOR
    assert '"decisiones_del_cliente"' in REGLAS_CONSTRUCTOR


def test_el_constructor_tambien_sabe_que_hacer_con_un_mensaje_sin_sentido():
    assert "MENSAJES SIN SENTIDO" in construir_sistema(Etapa.API, Agente.CONSTRUCTOR)


# ---------------------------------------------------------------------------
# Traspaso sin pérdidas
# ---------------------------------------------------------------------------


def test_decisiones_del_cliente_trae_todo_lo_dicho_antes_palabra_por_palabra():
    proyecto = _con_lo_dicho(completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO))
    decisiones = decisiones_del_cliente(proyecto, Etapa.DATOS)
    assert {"id": "P-001", "etapa": "producto", "pregunta": "¿Qué datos se guardan de cada persona?", "respuesta": DICHO_EN_RESPUESTA} in decisiones
    assert {"etapa": "producto", "mensaje": DICHO_EN_MENSAJE} in decisiones
    textos = json.dumps(decisiones, ensure_ascii=False)
    assert "asdasdasd" not in textos  # lo que no se entendió (T105) no es una decisión
    assert "Respuesta a P-001" not in textos  # la respuesta va una sola vez, junto a su pregunta


def test_el_constructor_recibe_lo_dicho_en_cada_etapa_tecnica():
    proyecto = _con_lo_dicho(completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO))
    for etapa in (Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.ARQUITECTURA):
        proyecto.etapa_actual = etapa
        proyecto.etapas[etapa].estado = EstadoEtapa.EN_CURSO
        contenido = construir_mensajes(proyecto, etapa, "hola", agente=Agente.CONSTRUCTOR)[-1]["content"]
        assert DICHO_EN_RESPUESTA in contenido and DICHO_EN_MENSAJE in contenido, etapa
        if etapa == Etapa.DATOS:
            # Lo que el cliente decide en Datos también sigue en las etapas siguientes.
            q = proyecto.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Historial o último valor?")
            q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, DICHO_EN_DATOS
        else:
            assert DICHO_EN_DATOS in contenido, etapa
        proyecto.etapas[etapa].estado = EstadoEtapa.APROBADA


def test_la_auditoria_final_tambien_recibe_los_mensajes_libres():
    proyecto = _con_lo_dicho(completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.ARQUITECTURA))
    contenido = construir_mensajes_preparacion(proyecto)[0]["content"]
    assert DICHO_EN_RESPUESTA in contenido and DICHO_EN_MENSAJE in contenido


def test_de_punta_a_punta_ninguna_llamada_del_constructor_pierde_lo_dicho():
    """Proyecto entero con un proveedor por agente: cada llamada del Constructor (propuestas automáticas,
    conversación y auditoría) lleva lo que el cliente le dijo al Entrevistador."""
    equipo = _equipo()
    proyecto = _con_lo_dicho(completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO))
    orq = Orquestador(proyecto, equipo)
    for etapa in (Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.PRUEBAS, Etapa.ARQUITECTURA):
        agente = Agente.PRUEBAS if etapa == Etapa.PRUEBAS else Agente.CONSTRUCTOR
        equipo[agente].agregar({"mensaje": "Propuesta.", "artefacto": copy.deepcopy(ARTEFACTOS[etapa])}, {"mensaje": "Ok."})
        assert necesita_propuesta(proyecto)
        orq.proponer(automatica=True)
        orq.turno("Revisé la propuesta")
        assert orq.aprobar() == [] or etapa == Etapa.PRUEBAS
        if proyecto.etapa_actual == etapa:  # Pruebas del fixture puede quedar con pendientes: se aprueba igual
            proyecto.etapas[etapa].estado = EstadoEtapa.APROBADA
            proyecto.etapa_actual = Etapa.ARQUITECTURA
            proyecto.etapas[Etapa.ARQUITECTURA].estado = EstadoEtapa.EN_CURSO
    orq.preparar()
    llamadas = equipo[Agente.CONSTRUCTOR].llamadas
    assert len(llamadas) == 9  # 4 propuestas, 4 conversaciones y la auditoría
    for llamada in llamadas:
        texto = json.dumps(llamada["mensajes"], ensure_ascii=False)
        assert DICHO_EN_RESPUESTA in texto and DICHO_EN_MENSAJE in texto
    assert not equipo[Agente.ENTREVISTADOR].llamadas


def test_el_traspaso_cabe_en_el_contexto_de_un_modelo_local():
    """22 respuestas de 300 caracteres (el largo típico del banco del caso de prueba) ocupan menos de 3.000
    tokens: caben en los 16 384 de LM Studio junto al resto del contexto (~4.000) y la respuesta."""
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO)
    for _ in range(22):
        p = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Una pregunta corta de Producto?")
        p.estado, p.respuesta = EstadoPregunta.RESPONDIDA, "x" * 300
    tokens = len(json.dumps(decisiones_del_cliente(proyecto, Etapa.DATOS), ensure_ascii=False)) / 3.5
    assert tokens < 3000


# ---------------------------------------------------------------------------
# Propuesta automática al entrar a la etapa
# ---------------------------------------------------------------------------


def test_al_aprobar_producto_datos_necesita_su_propuesta():
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO)
    assert necesita_propuesta(proyecto)
    assert not necesita_propuesta(Proyecto.nuevo("P", "idea"))  # Producto tiene su propio inicio (T53)
    assert not necesita_propuesta(completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.ARQUITECTURA))  # Revisión


def test_la_propuesta_automatica_queda_marcada_y_no_se_repite():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO)
    equipo[Agente.CONSTRUCTOR].agregar({"mensaje": "Propuesta.", "artefacto": copy.deepcopy(ARTEFACTOS[Etapa.DATOS])})
    orq = Orquestador(proyecto, equipo)
    assert orq.proponer(automatica=True).agente == Agente.CONSTRUCTOR
    assert proyecto.mensajes[-2].contenido == MENSAJE_PROPUESTA_AUTOMATICA
    assert not necesita_propuesta(proyecto)
    with pytest.raises(ErrorIdeator) as error:
        orq.proponer(automatica=True)
    assert error.value.codigo == "YA_INICIADO"


def test_si_ya_escribieron_en_la_etapa_no_se_propone_sola():
    proyecto = completar_hasta(Proyecto.nuevo("P", "idea"), Etapa.PRODUCTO)
    Orquestador(proyecto, _equipo()).turno("Antes de proponer, quiero contarte algo")
    assert not necesita_propuesta(proyecto)
