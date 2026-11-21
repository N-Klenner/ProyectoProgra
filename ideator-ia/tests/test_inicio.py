"""Primer turno automático: al crear el proyecto la IA arranca sola con la pregunta más importante."""

import pytest

from ideator.esquemas.comunes import Etapa
from ideator.orquestador import ErrorIdeator, necesita_inicio
from ideator.prompts.textos import PRIORIDADES_PRODUCTO


def test_proyecto_nuevo_necesita_inicio(proyecto):
    assert necesita_inicio(proyecto)


def test_iniciar_registra_idea_y_hasta_tres_preguntas_cortas(orquestador, proyecto, falso):
    falso.agregar({
        "mensaje": "Hola. Entiendo que quieres comparar precios de farmacias.",
        "cambios": [{"campo": "problema", "respaldo": "Comparar ofertas de farmacias", "valor": "Comparar precios obliga a revisar varias farmacias."}],
        "preguntas_nuevas": [
            {"texto": "¿Quiénes usarán la app y necesitan cuenta?", "bloqueante": True, "motivo": "Cambia datos y API"},
            {"texto": "¿Cómo se llama?", "bloqueante": True, "motivo": "x"},
            {"texto": "¿Es web o móvil?", "bloqueante": False},
            {"texto": "¿Hay pagos?", "bloqueante": False},
        ],
        "preguntas_resueltas": ["P-009"],
    })
    resultado = orquestador.iniciar()

    # Hasta tres preguntas cortas (T69), y sigue habiendo como máximo una bloqueante (T45)
    assert [p.texto for p in resultado.preguntas_nuevas] == [
        "¿Quiénes usarán la app y necesitan cuenta?", "¿Cómo se llama?", "¿Es web o móvil?",
    ]
    assert [p.bloqueante for p in resultado.preguntas_nuevas] == [True, False, False]
    assert resultado.campos_cambiados == ["problema"]
    # En la conversación queda la idea del usuario, no la instrucción interna
    assert [(m.rol, m.contenido) for m in proyecto.mensajes] == [
        ("usuario", f"Idea inicial: {proyecto.idea_inicial}"),
        ("asistente", "Hola. Entiendo que quieres comparar precios de farmacias."),
    ]
    # La IA recibió la instrucción de inicio y el orden de prioridades (T125: una sola vez, en el sistema)
    enviado = falso.llamadas[0]["mensajes"][-1]["content"]
    sistema = falso.llamadas[0]["sistema"]
    assert "primer turno" in enviado and PRIORIDADES_PRODUCTO in sistema
    assert (enviado + sistema).count(PRIORIDADES_PRODUCTO) == 1
    assert proyecto.idea_inicial in enviado
    assert not necesita_inicio(proyecto)


def test_iniciar_sin_pregunta_se_reintenta(orquestador, proyecto, falso):
    falso.agregar(
        {"mensaje": "Hola."},
        {"mensaje": "Hola.", "preguntas_nuevas": [{"texto": "¿Qué problema resuelve y para quién?", "bloqueante": False}]},
    )
    resultado = orquestador.iniciar()
    assert resultado.reintentos == 1
    assert "Falta la pregunta" in falso.llamadas[1]["mensajes"][-1]["content"]
    assert len(proyecto.preguntas) == 1


def test_iniciar_fallido_no_modifica_el_proyecto(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "x"}, {"mensaje": "x"}, {"mensaje": "x"})
    with pytest.raises(ErrorIdeator) as error:
        orquestador.iniciar()
    assert error.value.codigo == "IA_RESPUESTA_INVALIDA"
    assert proyecto.mensajes == [] and proyecto.preguntas == []
    assert necesita_inicio(proyecto)  # se puede reintentar


def test_iniciar_dos_veces_o_tras_escribir_es_ya_iniciado(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "Hola"})
    orquestador.turno("Quiero comparar precios")  # el usuario escribió primero: eso cuenta como inicio
    with pytest.raises(ErrorIdeator) as error:
        orquestador.iniciar()
    assert error.value.codigo == "YA_INICIADO"
    assert len(falso.llamadas) == 1


def test_no_necesita_inicio_fuera_de_producto(orquestador, proyecto):
    proyecto.etapa_actual = Etapa.DATOS
    assert not necesita_inicio(proyecto)


def test_pregunta_con_varias_interrogaciones_queda_en_la_primera(orquestador, proyecto, falso):
    """T69: caso real de LM Studio, una pregunta que mezclaba el tema con tres soluciones técnicas."""
    falso.agregar({
        "mensaje": "Hola.",
        "preguntas_nuevas": [{
            "texto": (
                "¿De dónde obtendrás los datos de precios y stock? ¿Planeas conectar directamente con las bases "
                "de datos de las farmacias (requiriendo acuerdos comerciales), usar una API de terceros que ya "
                "recopile estos datos, o permitir que los usuarios ingresen manualmente la información?"
            ),
            "opciones": ["Los sitios web de las farmacias", "Los mismos usuarios", "Todavía no lo sé"],
            "bloqueante": False,
        }],
    })
    resultado = orquestador.iniciar()
    pregunta = resultado.preguntas_nuevas[0]
    assert pregunta.texto == "¿De dónde obtendrás los datos de precios y stock?"
    assert pregunta.opciones == ["Los sitios web de las farmacias", "Los mismos usuarios", "Todavía no lo sé"]
    assert ("pregunta_acotada", "P-001: se dejó solo la primera interrogación") in [
        (e.accion, e.detalle) for e in proyecto.auditoria
    ]


def test_acotar_pregunta_respeta_las_preguntas_simples():
    from ideator.orquestador.orquestador import acotar_pregunta

    assert acotar_pregunta("¿Web o móvil?") == "¿Web o móvil?"
    assert acotar_pregunta("  Para el MVP: ¿quiénes la usan? ") == "Para el MVP: ¿quiénes la usan?"
    assert acotar_pregunta("Describe el recorrido principal") == "Describe el recorrido principal"
    assert acotar_pregunta("¿Quién la usa? ¿Necesita cuenta?") == "¿Quién la usa?"


def test_la_instruccion_pide_preguntas_cortas_sin_jerga(orquestador, falso):
    falso.agregar({"mensaje": "Hola.", "preguntas_nuevas": [{"texto": "¿Quién la usa?", "bloqueante": False}]})
    orquestador.iniciar()
    sistema = falso.llamadas[0]["sistema"]
    assert "UNA sola oración corta" in sistema and "sin jerga" in sistema
    assert "TRES preguntas cortas" in falso.llamadas[0]["mensajes"][-1]["content"]
