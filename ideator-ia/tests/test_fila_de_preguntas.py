"""T72: ThinkIT muestra una sola pregunta a la vez; la IA mantiene una fila de hasta 3 y la revisa.

Reproduce lo que vio Nico en la prueba con LM Studio: P-005 y P-006 aparecieron juntas en pantalla.
"""

import json

from ideator.orquestador.cobertura import es_de_respaldo  # T107: la pregunta de cobertura no es de la IA
from ideator.esquemas.comunes import EstadoEtapa, EstadoPregunta, Etapa
from ideator.orquestador import cola
from ideator.orquestador.orquestador import Orquestador

from conftest import completar_hasta


def _p(texto, **extra):
    return {"texto": texto, "bloqueante": False, **extra}


def _turno(falso, orquestador, mensaje="algo", **respuesta):
    falso.agregar({"mensaje": "ok", **respuesta})
    return orquestador.turno(mensaje)


def _visible(orquestador):
    vista = orquestador.en_pantalla()
    return vista.texto if vista else None


def test_el_inicio_prepara_tres_pero_muestra_una(orquestador, proyecto, falso):
    falso.agregar({
        "mensaje": "Hola.",
        "preguntas_nuevas": [_p("¿Para quién es?"), _p("¿Necesitan cuenta?"), _p("¿De dónde salen los precios?")],
    })
    orquestador.iniciar()
    assert [p.texto for p in orquestador.fila()] == ["¿Para quién es?", "¿Necesitan cuenta?", "¿De dónde salen los precios?"]
    assert _visible(orquestador) == "¿Para quién es?"


def test_caso_de_nico_dos_preguntas_en_el_mismo_turno_se_ven_de_a_una(orquestador, proyecto, falso):
    # Como P-005 (mapa) y P-006 (tiempo de viaje) en la captura: llegan juntas, se ve solo la primera.
    _turno(falso, orquestador, preguntas_nuevas=[
        _p("¿La app debe mostrar el mapa con las farmacias?"),
        _p("¿Quieres que calcule el tiempo para llegar?"),
    ])
    assert _visible(orquestador) == "¿La app debe mostrar el mapa con las farmacias?"
    primera = orquestador.en_pantalla()
    falso.agregar({"mensaje": "Anotado."})
    orquestador.responder(primera.id, "Sí, con mapa")
    # Al responderla aparece la segunda, sin preguntas nuevas de la IA
    assert _visible(orquestador) == "¿Quieres que calcule el tiempo para llegar?"


def test_la_ia_solo_completa_la_fila_hasta_tres(orquestador, proyecto, falso):
    _turno(falso, orquestador, preguntas_nuevas=[_p("¿A?"), _p("¿B?")])
    resultado = _turno(falso, orquestador, preguntas_nuevas=[_p("¿C?"), _p("¿D?"), _p("¿E?")])
    assert [p.texto for p in resultado.preguntas_nuevas] == ["¿C?"]
    assert len(orquestador.fila()) == cola.MAX_FILA
    omitidas = [e.detalle for e in proyecto.auditoria if e.accion == "pregunta_omitida"]
    assert len(omitidas) == 2 and "¿D?" in omitidas[0]
    # Con la fila llena no entra ninguna
    resultado = _turno(falso, orquestador, preguntas_nuevas=[_p("¿F?")])
    assert resultado.preguntas_nuevas == []


def test_con_mas_propuestas_que_cupo_se_guardan_las_mas_prioritarias(orquestador, proyecto, falso):
    # Orden de PRIORIDADES_PRODUCTO: usuarios antes que plataforma y que el nombre.
    _turno(falso, orquestador, preguntas_nuevas=[
        _p("¿Cómo se llama?", campo_afectado="nombre_producto"),
        _p("¿Es web o móvil?", campo_afectado="plataformas"),
        _p("¿Quién la usa?", campo_afectado="usuarios"),
        _p("¿Qué problema resuelve?", campo_afectado="problema"),
    ])
    assert [p.texto for p in orquestador.fila()] == ["¿Qué problema resuelve?", "¿Quién la usa?", "¿Es web o móvil?"]


def test_una_contradiccion_pasa_adelante_en_la_fila(orquestador, proyecto, falso):
    # Un choque entre decisiones se resuelve antes de seguir preguntando; la pregunta que estaba en
    # pantalla vuelve después, y la contradicción entra aunque la fila esté llena.
    _turno(falso, orquestador, preguntas_nuevas=[_p("¿A?"), _p("¿B?"), _p("¿C?")])
    _turno(falso, orquestador, contradicciones=[{
        "descripcion": "Dijiste que no hay cuentas y ahora pides alertas por usuario.", "severidad": "advertencia",
        "antes": "No quiero que haya cuentas", "ahora": "Quiero alertas para cada usuario",
    }])
    textos = [p.texto for p in orquestador.fila()]
    assert textos[0].startswith("Contradicción:")
    assert textos[1:] == ["¿A?", "¿B?", "¿C?"]


def test_la_ia_retira_una_pregunta_que_ya_no_aplica(orquestador, proyecto, falso):
    _turno(falso, orquestador, preguntas_nuevas=[_p("¿Necesitan cuenta?"), _p("¿Qué datos pide el registro?")])
    registro = orquestador.fila()[1]
    resultado = _turno(
        falso, orquestador, "No habrá cuentas",
        preguntas_resueltas=["P-001"],
        preguntas_retiradas=[{"id": registro.id, "motivo": "No hay cuentas, así que no hay registro."}],
    )
    assert resultado.preguntas_retiradas == [registro]
    assert registro.estado == EstadoPregunta.DESCARTADA
    assert registro.respuesta == "Ya no aplica: No hay cuentas, así que no hay registro."
    assert cola.es_retirada(registro)
    assert [q for q in orquestador.fila() if not es_de_respaldo(q, orquestador.proyecto)] == []
    assert any(e.accion == "pregunta_retirada" for e in proyecto.auditoria)


def test_no_se_retiran_las_de_la_auditoria_ni_la_que_se_esta_respondiendo(orquestador, proyecto, falso):
    p1 = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿A?")
    p2 = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="Falta definir algo.", origen="preparacion")
    falso.agregar({"mensaje": "ok", "preguntas_retiradas": [{"id": p1.id}, {"id": p2.id}]})
    orquestador.responder(p1.id, "Sí")
    assert p1.estado == EstadoPregunta.RESPONDIDA and p1.respuesta == "Sí"
    assert p2.estado == EstadoPregunta.ABIERTA


def test_las_contradicciones_y_bloqueantes_van_antes_que_el_resto(proyecto):
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿A?")
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿B?", bloqueante=True, motivo="x")
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="Contradicción: X", origen="contradiccion")
    proyecto.agregar_pregunta(etapa=Etapa.DATOS, texto="¿De otra etapa?")
    assert [p.texto for p in cola.fila(proyecto, Etapa.PRODUCTO)] == ["Contradicción: X", "¿B?", "¿A?"]
    assert cola.en_pantalla(proyecto, Etapa.PRODUCTO).texto == "Contradicción: X"
    assert cola.cupo(proyecto, Etapa.PRODUCTO) == 0
    assert cola.en_pantalla(proyecto, Etapa.FRONTEND) is None


def test_en_la_revision_las_abiertas_de_todas_las_etapas_forman_una_sola_fila(proyecto, falso):
    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    for etapa in (Etapa.PRODUCTO, Etapa.DATOS, Etapa.API):
        proyecto.agregar_pregunta(etapa=etapa, texto=f"¿Duda de {etapa.value}?", orden=1)
    proyecto.etapa_actual = Etapa.ARQUITECTURA
    proyecto.etapas[Etapa.ARQUITECTURA].estado = EstadoEtapa.EN_CURSO
    orq = Orquestador(proyecto, falso)
    assert orq.aprobar() == []
    assert proyecto.etapa_actual == Etapa.REVISION
    assert len(orq.fila()) == 3
    assert orq.en_pantalla().texto == "¿Duda de producto?"


def test_el_prompt_explica_la_fila(orquestador, proyecto, falso):
    _turno(falso, orquestador, preguntas_nuevas=[_p("¿A?")])
    _turno(falso, orquestador)
    sistema = falso.llamadas[-1]["sistema"]
    assert "UNA sola pregunta a la vez" in sistema and "preguntas_retiradas" in sistema
    contexto = json.loads(falso.llamadas[-1]["mensajes"][-1]["content"].split("\n", 1)[1].split("\n\nMENSAJE")[0])
    assert contexto["preguntas_abiertas"][0]["lugar"] == "en pantalla"
    assert contexto["cupo_preguntas_nuevas"] == 2
