"""T57: las preguntas de la auditoría final se cierran solas cuando su dato se completa."""

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.orquestador.orquestador import RESPUESTA_CERRADA_SOLA
from ideator.preparacion import problemas_para_generar

RESUMEN = "Producto: Falta el resumen del producto (qué es, en 2 a 4 frases)."


def _sin_resumen(proyecto):
    artefacto = dict(proyecto.etapas[Etapa.PRODUCTO].artefacto, resumen=None)
    proyecto.guardar_artefacto(Etapa.PRODUCTO, artefacto, "prueba")


def _completar_resumen(falso):
    falso.agregar({"mensaje": "Listo.", "cambios": [{"etapa": "producto", "campo": "resumen", "respaldo": "app de farmacias", "valor": "App de farmacias."}]})


def test_completar_el_dato_cierra_la_pregunta(orquestador, proyecto_completo, falso):
    _sin_resumen(proyecto_completo)
    pregunta = orquestador.preparar().preguntas_nuevas[0]
    assert pregunta.texto == RESUMEN and pregunta.bloqueante
    assert pregunta.campo_afectado == "producto.resumen"

    _completar_resumen(falso)
    resultado = orquestador.turno("El resumen es: app de farmacias.")
    assert pregunta.estado == EstadoPregunta.RESPONDIDA
    assert pregunta.respuesta == RESPUESTA_CERRADA_SOLA
    assert pregunta in resultado.preguntas_resueltas
    assert not any("Pregunta bloqueante" in p for p in problemas_para_generar(proyecto_completo, forzar=True))


def test_al_responderla_queda_la_respuesta_del_usuario(orquestador, proyecto_completo, falso):
    _sin_resumen(proyecto_completo)
    pregunta = orquestador.preparar().preguntas_nuevas[0]
    _completar_resumen(falso)
    orquestador.responder(pregunta.id, "Una app de farmacias")
    assert pregunta.estado == EstadoPregunta.RESPONDIDA
    assert "Una app de farmacias" in pregunta.respuesta


def test_volver_a_auditar_cierra_las_preguntas_viejas(orquestador, proyecto_completo):
    """Proyectos con preguntas creadas antes de T56/T57, cuyo dato ya se completó."""
    vieja = proyecto_completo.agregar_pregunta(
        etapa=Etapa.REVISION, texto="Falta definir «resumen» en la etapa Producto.", bloqueante=True,
        origen="preparacion", campo_afectado="producto",
    )
    resultado = orquestador.preparar()
    assert vieja.estado == EstadoPregunta.RESPONDIDA
    assert vieja in resultado.preguntas_cerradas


def test_si_el_dato_sigue_vacio_se_vuelve_a_preguntar(orquestador, proyecto_completo):
    _sin_resumen(proyecto_completo)
    primera = orquestador.preparar().preguntas_nuevas[0]
    orquestador.descartar(primera.id)
    segunda = orquestador.preparar().preguntas_nuevas
    assert [p.texto for p in segunda] == [RESUMEN]


def test_las_preguntas_de_la_ia_no_se_cierran_solas(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Un vacío.", "vacios": [
        {"etapa": "frontend", "descripcion": "GPS", "pregunta": "¿Cuánto espera al GPS?", "bloqueante": True}]})
    pregunta = orquestador.preparar().preguntas_nuevas[0]
    falso.agregar({"mensaje": "ok"})
    orquestador.turno("hola")
    assert pregunta.estado == EstadoPregunta.ABIERTA
