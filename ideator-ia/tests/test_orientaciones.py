"""T112: las orientaciones («Usar como punto de partida») vuelven a aparecer.

Caso de Nico (21-11, Qwen 3.5 9B, Producto): P-005 «¿Qué pasa si una farmacia no tiene el medicamento en
stock: quieres ver alternativas similares o solo avisar que no hay disponibilidad?» llegó sin orientación.
Desde T45, la regla 5 del Entrevistador pedía dejar "sugerencia" vacía en toda pregunta sobre qué quiere el
usuario o el alcance, que en Producto son casi todas. Además, las preguntas de cobertura (T107) no traían
ninguna. La interfaz (T47/T71) nunca dejó de mostrarlas.
"""

import re

import pytest

from ideator.esquemas.comunes import Agente, Etapa
from ideator.esquemas.respuestas import PreguntaNueva
from ideator.orquestador import cobertura
from ideator.orquestador.orientacion import nombres_desconocidos
from ideator.prompts.constructor import construir_sistema

# P-005 tal como la mandó Qwen (captura de Nico), más la orientación que pide la regla 5 nueva.
P005_QWEN = {
    "texto": (
        "¿Qué pasa si una farmacia no tiene el medicamento en stock: quieres ver alternativas similares o "
        "solo avisar que no hay disponibilidad?"
    ),
    "motivo": "Para saber cómo manejar la falta de stock del producto buscado.",
    "bloqueante": False,
    "campo_afectado": "casos_borde",
}


def test_regla_5_pide_orientacion_en_cada_pregunta_salvo_lo_que_solo_sabe_el_usuario():
    sistema = construir_sistema(Etapa.PRODUCTO, Agente.ENTREVISTADOR)
    assert "en cada pregunta, una orientación breve" in sistema
    assert "únicamente el usuario sabe" in sistema
    assert "deja \"sugerencia\" vacía: ahí se pregunta para entender" not in sistema
    # Sigue la regla de T68: nada de marcas que el usuario no nombró.
    assert "NO nombres marcas" in sistema


def test_la_orientacion_de_la_ia_llega_a_la_pregunta(orquestador, proyecto, falso):
    orientacion = "Lo habitual es mostrar otras farmacias cercanas que sí lo tengan, para no dejar a la persona sin opción."
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{**P005_QWEN, "sugerencia": orientacion}]})
    [pregunta] = orquestador.turno("Las sucursales con stock, con precio y distancia.").preguntas_nuevas
    assert pregunta.sugerencia == orientacion


def test_la_orientacion_que_qwen_manda_como_lista_se_escribe_como_texto(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{
        **P005_QWEN,
        "sugerencia": ["Lo habitual es mostrar alternativas cercanas", "así la persona no se queda sin opción"],
        "motivo": {"razon": "manejar la falta de stock"},
    }]})
    resultado = orquestador.turno("Las sucursales con stock, con precio y distancia.")
    assert resultado.reintentos == 0 and len(falso.llamadas) == 1
    [pregunta] = resultado.preguntas_nuevas
    assert pregunta.sugerencia == "Lo habitual es mostrar alternativas cercanas; así la persona no se queda sin opción"
    assert pregunta.motivo == "razon: manejar la falta de stock"


def test_sigue_quitando_las_marcas_inventadas_en_producto(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{
        **P005_QWEN, "sugerencia": "Lo habitual es mostrar alternativas (como Farmaplus) cercanas.",
    }]})
    [pregunta] = orquestador.turno("Las sucursales con stock.").preguntas_nuevas
    assert pregunta.sugerencia == "Lo habitual es mostrar alternativas cercanas."


def test_la_falta_de_cobertura_es_generica():
    # Lo que el programa dice que falta no nombra un rubro (pedido de Nico, sin overfitting). La pregunta y su
    # orientación las escribe la IA (T129).
    for _, texto in cobertura.CAMPOS_COBERTURA:
        assert nombres_desconocidos(texto, []) == []
        assert not re.search(r"farmac|remedio|medicament|stock|precio|reserva|curso|inventario", texto, re.I)


def test_la_pregunta_de_cobertura_llega_con_la_orientacion_de_la_ia(orquestador, proyecto, falso):
    # Con el problema, los usuarios y el contexto definidos, la siguiente falta es «plataformas».
    artefacto = dict(proyecto.etapas[Etapa.PRODUCTO].artefacto)
    artefacto.update(problema="Comparar ofertas", usuarios=[{"id": "U-01", "nombre": "Persona que compra"}], contexto="En la calle")
    proyecto.guardar_artefacto(Etapa.PRODUCTO, artefacto, "prueba")
    falso.agregar({"mensaje": "ok"})
    falso.agregar_cobertura({"pregunta": {
        "texto": "¿Dónde compararás las ofertas: en el celular o en el computador?", "bloqueante": False,
        "opciones": ["En el celular", "En el computador"], "campo_afectado": "plataformas",
        "sugerencia": "Lo habitual es partir con una sola plataforma.",
    }})
    orquestador.turno("Hola")
    [pregunta] = [q for q in proyecto.preguntas if cobertura.es_de_respaldo(q, proyecto)]
    assert pregunta.campo_afectado == "plataformas"
    assert pregunta.texto == "¿Dónde compararás las ofertas: en el celular o en el computador?"
    assert pregunta.sugerencia == "Lo habitual es partir con una sola plataforma."


def test_pregunta_nueva_sin_orientacion_sigue_siendo_valida():
    assert PreguntaNueva(**P005_QWEN).sugerencia is None
