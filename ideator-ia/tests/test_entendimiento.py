"""T105: a un mensaje sin sentido se responde «Lo siento, no entendí…» y no se registra nada.

Lo importante es no pasarse de estricto: un mensaje coherente nunca debe tomarse como garabato.
"""

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.orquestador import entendimiento
from ideator.prompts.constructor import construir_sistema
from ideator.prompts.textos import REGLA_ENTENDIDO

GARABATOS = ["adsada", "asdasdasd", "sdfgh", "???", "qwerty", "aaaa", "asdfg", "kjhkjh", "...", "hjkhjk lkjlkj", "zxcvb"]

# Mensajes coherentes que el filtro NO puede tocar (respuestas cortas, siglas, números, faltas, risas, etc.).
COHERENTES = [
    "sí", "si", "no", "ok", "dale", "listo", "API", "SQL", "RF-01", "3", "la segunda", "jajaja", "desde",
    "rrhh", "html", "salsa", "falda", "web", "app", "Android", "PostgreSQL 16", "nose", "q tal", "xq no",
    "hola", "gracias", "ninguna", "todas", "las dos", "ambas", "mmm no sé", "CLP", "2FA", "OAuth", "JWT",
    "pdf", "csv", "Chile", "react", "hazlo", "Se llama Comparador", "quiero una app de farmacias",
    "Los precios salen de los sitios web de cada cadena", "yes", "maybe", "asi esta bien", "tal cual",
]


@pytest.mark.parametrize("texto", GARABATOS)
def test_detecta_garabatos(texto):
    assert entendimiento.parece_garabato(texto)


@pytest.mark.parametrize("texto", COHERENTES)
def test_no_es_estricto_con_mensajes_coherentes(texto):
    assert not entendimiento.parece_garabato(texto)


def test_la_ia_solo_puede_no_entender_textos_cortos():
    assert entendimiento.se_puede_no_entender("flurp blorp", None)
    largo = "Necesito que la app muestre las farmacias cercanas con stock y precio"
    assert not entendimiento.se_puede_no_entender(largo, None)
    for corto in ["sí", "ok", "RF-02", "3", "Android"]:
        if corto == "Android":
            assert not entendimiento.se_puede_no_entender(corto, ["Android", "iOS"])
        else:
            assert not entendimiento.se_puede_no_entender(corto, None)


def test_garabato_no_llama_a_la_ia_ni_registra(orquestador, proyecto, falso):
    resultado = orquestador.turno("adsada")
    assert resultado.entendido is False
    assert resultado.mensaje == entendimiento.MENSAJE_NO_ENTENDI
    assert falso.llamadas == []
    assert resultado.campos_cambiados == [] and resultado.preguntas_nuevas == []
    assert proyecto.preguntas == [] and proyecto.supuestos == []
    assert [m.contenido for m in proyecto.mensajes] == ["adsada", entendimiento.MENSAJE_NO_ENTENDI]


def test_la_ia_dice_que_no_entendio_y_no_se_registra(orquestador, proyecto, falso):
    falso.agregar({
        "entendido": False, "mensaje": "?",
        "cambios": [{"campo": "nombre_producto", "respaldo": "flurp", "valor": "Flurp"}],
        "supuestos_nuevos": ["Algo inventado"],
    })
    resultado = orquestador.turno("flurp blorp")
    assert resultado.entendido is False
    assert resultado.mensaje == entendimiento.MENSAJE_NO_ENTENDI
    assert proyecto.artefacto(Etapa.PRODUCTO).nombre_producto in (None, "")
    assert proyecto.supuestos == []


def test_si_la_ia_se_equivoca_con_un_texto_largo_se_atiende_igual(orquestador, proyecto, falso):
    falso.agregar({
        "entendido": False, "mensaje": "Registré el nombre.",
        "cambios": [{"campo": "nombre_producto", "respaldo": "Se llama Comparador", "valor": "Comparador"}],
    })
    resultado = orquestador.turno("La aplicación se llama Comparador y es para comparar farmacias")
    assert resultado.entendido is True
    assert proyecto.artefacto(Etapa.PRODUCTO).nombre_producto == "Comparador"


def test_respuesta_sin_sentido_deja_la_pregunta_abierta(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Web o móvil?", "bloqueante": True}]})
    orquestador.turno("Hola")
    resultado = orquestador.responder("P-001", "asdasd")
    assert resultado.entendido is False
    pregunta = proyecto.pregunta("P-001")
    assert pregunta.estado == EstadoPregunta.ABIERTA and not pregunta.respuesta
    # Una respuesta corta coherente sí la cierra.
    falso.agregar({"mensaje": "Anotado."})
    assert orquestador.responder("P-001", "web").entendido
    assert proyecto.pregunta("P-001").estado == EstadoPregunta.RESPONDIDA


def test_la_regla_va_solo_al_agente_que_conversa():
    assert REGLA_ENTENDIDO in construir_sistema(Etapa.PRODUCTO)
    assert REGLA_ENTENDIDO in construir_sistema(Etapa.PRUEBAS)
    from ideator.esquemas.comunes import Agente
    assert REGLA_ENTENDIDO not in construir_sistema(Etapa.PRODUCTO, Agente.CONSTRUCTOR)
