"""T116: un solo estado de la Revisión final, auditoría automática al entrar y su resultado en el chat.

Caso que lo motivó (21-11-2026): el panel decía «Todo listo: no quedan bloqueantes, pendientes ni
inconsistencias» mientras una pregunta de la auditoría seguía abierta en el chat, y el chat invitaba a
«Ejecutar la auditoría final» aunque ya se había hecho. Las pruebas usan textos genéricos, sin un rubro.
"""

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.orquestador import ErrorIdeator
from ideator.preparacion import (
    MENSAJE_AUDITORIA_AUTOMATICA,
    MENSAJE_AUDITORIA_PEDIDA,
    estado_revision,
    necesita_auditoria,
    problemas_para_generar,
    puntos_para_generar,
)

VACIO = {
    "etapa": "producto",
    "descripcion": "Falta decidir qué ve la persona cuando no hay resultados.",
    "pregunta": "¿Qué ve la persona cuando no hay resultados?",
    "opciones": ["Un aviso con una sugerencia", "La lista vacía"],
}


def test_antes_de_la_revision_esta_bloqueada(proyecto):
    assert estado_revision(proyecto).estado == "bloqueada"
    assert not necesita_auditoria(proyecto)


def test_al_llegar_a_la_revision_falta_auditar_y_corre_sola(orquestador, proyecto_completo, falso):
    assert necesita_auditoria(proyecto_completo)
    assert estado_revision(proyecto_completo).estado == "sin_auditar"
    falso.agregar({"mensaje": "Revisé el proyecto completo."})
    orquestador.preparar(automatica=True)
    assert not necesita_auditoria(proyecto_completo)
    assert estado_revision(proyecto_completo).estado == "lista"
    # El resultado queda en el chat de la Revisión, no solo en un recuadro del panel.
    usuario, ia = proyecto_completo.mensajes_de(Etapa.REVISION)[-2:]
    assert usuario.contenido == MENSAJE_AUDITORIA_AUTOMATICA
    assert ia.rol == "asistente"
    assert ia.contenido.startswith("Revisé el proyecto completo.")
    assert "ya puedes generar los documentos" in ia.contenido


def test_la_automatica_no_se_repite(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)
    # Otra pestaña u otro integrante la pide de nuevo: no se llama a la IA otra vez.
    with pytest.raises(ErrorIdeator) as error:
        orquestador.preparar(automatica=True)
    assert error.value.codigo == "YA_INICIADO"


def test_con_una_pregunta_abierta_nunca_dice_lista(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Me falta un detalle.", "vacios": [VACIO]})
    resultado = orquestador.preparar(automatica=True)
    [pregunta] = resultado.preguntas_nuevas
    assert not pregunta.bloqueante
    estado = estado_revision(proyecto_completo)
    assert estado.estado == "preguntas"
    assert [p.id for p in estado.preguntas_sin_responder] == [pregunta.id]
    # Se puede generar (T87), pero el estado no dice «lista» mientras la pregunta siga abierta.
    assert problemas_para_generar(proyecto_completo) == []
    ia = proyecto_completo.mensajes_de(Etapa.REVISION)[-1]
    assert "Me queda una pregunta para ti" in ia.contenido
    # Al responderla, pasa a «lista».
    pregunta.estado = EstadoPregunta.RESPONDIDA
    assert estado_revision(proyecto_completo).estado == "lista"


def test_una_bloqueante_es_un_punto_que_falta_con_su_codigo(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Hay algo vital.", "vacios": [{**VACIO, "bloqueante": True}]})
    [pregunta] = orquestador.preparar(automatica=True).preguntas_nuevas
    assert pregunta.bloqueante
    estado = estado_revision(proyecto_completo)
    assert estado.estado == "faltan"
    [punto] = estado.puntos
    assert punto.tipo == "bloqueante" and punto.pregunta == pregunta.id
    assert "falta resolver" in proyecto_completo.mensajes_de(Etapa.REVISION)[-1].contenido


def test_los_puntos_dan_los_mismos_textos_que_los_problemas(proyecto_completo):
    proyecto_completo.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Algo vital?", bloqueante=True)
    puntos = puntos_para_generar(proyecto_completo)
    assert [p.texto for p in puntos] == problemas_para_generar(proyecto_completo)
    assert {p.tipo for p in puntos} == {"bloqueante", "auditoria"}
    # La auditoría pendiente es un estado propio, no un punto de la lista.
    assert all(p.tipo != "auditoria" for p in estado_revision(proyecto_completo).puntos)


def test_revisar_de_nuevo_no_busca_preguntas_nuevas(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)
    llamadas = len(falso.llamadas)
    orquestador.preparar()
    assert len(falso.llamadas) == llamadas  # T87: la segunda ejecución no llama a la IA
    usuario, ia = proyecto_completo.mensajes_de(Etapa.REVISION)[-2:]
    assert usuario.contenido == MENSAJE_AUDITORIA_PEDIDA
    assert ia.contenido.startswith("Revisé de nuevo el proyecto")


def test_al_generar_ninguna_pregunta_queda_abierta(orquestador, proyecto_completo, falso, tmp_path):
    # Una pregunta que no bloquea, de una etapa ya aprobada: en la Revisión se ve en el chat como las demás.
    otra = proyecto_completo.agregar_pregunta(etapa=Etapa.FRONTEND, texto="¿Qué color tiene el aviso?", opciones=["Neutro"])
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)
    assert estado_revision(proyecto_completo).estado == "preguntas"
    orquestador.generar(str(tmp_path))
    assert otra.estado == EstadoPregunta.DESCARTADA
    assert "Se asume: Neutro" in otra.respuesta
    assert estado_revision(proyecto_completo).estado == "lista"


def test_reabrir_vuelve_a_pedir_la_auditoria(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)
    proyecto_completo.preparacion_en_version = None  # lo que hace reabrir una etapa
    assert necesita_auditoria(proyecto_completo)
    assert estado_revision(proyecto_completo).estado == "sin_auditar"


def test_con_puntos_que_faltan_el_chat_no_dice_que_esta_lista(orquestador, proyecto_completo, falso):
    # T150: Salud Familiar (4-dic): «La especificación está lista.» y, abajo, «Antes de generar falta resolver…».
    proyecto_completo.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Algo vital?", bloqueante=True)
    proyecto_completo.agregar_pregunta(etapa=Etapa.API, texto="¿Otra cosa vital?", bloqueante=True)
    falso.agregar({"mensaje": "La especificación está lista. Los detalles técnicos quedaron como supuestos."})
    orquestador.preparar(automatica=True)
    ia = proyecto_completo.mensajes_de(Etapa.REVISION)[-1].contenido
    assert "está lista" not in ia
    assert "Los detalles técnicos quedaron como supuestos." in ia
    assert "Antes de generar falta resolver 2 puntos: aparecen en el panel Documentos." in ia


def test_t156_tampoco_dice_que_esta_casi_lista(orquestador, proyecto_completo, falso):
    proyecto_completo.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Algo vital?", bloqueante=True)
    falso.agregar({"mensaje": "La especificación está casi lista. Queda una decisión pendiente: si se guardan los resúmenes."})
    orquestador.preparar(automatica=True)
    ia = proyecto_completo.mensajes_de(Etapa.REVISION)[-1].contenido
    assert "casi lista" not in ia
    assert "Queda una decisión pendiente" in ia


def test_t156_reabrir_de_verdad_y_volver_a_aprobar_pide_la_auditoria(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)
    assert not necesita_auditoria(proyecto_completo)
    orquestador.reabrir(Etapa.PRUEBAS)
    for etapa in (Etapa.PRUEBAS, Etapa.ARQUITECTURA):
        assert orquestador.aprobar() == [], etapa
    assert proyecto_completo.etapa_actual == Etapa.REVISION
    assert necesita_auditoria(proyecto_completo)
    falso.agregar({"mensaje": "Listo."})
    orquestador.preparar(automatica=True)  # antes: 409 YA_INICIADO
    assert not necesita_auditoria(proyecto_completo)
