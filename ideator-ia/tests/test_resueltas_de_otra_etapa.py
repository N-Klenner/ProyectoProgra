"""T59: la IA solo cierra preguntas de la etapa en la que se conversa."""

from ideator.esquemas.comunes import EstadoPregunta, Etapa

from conftest import completar_hasta


def test_no_cierra_una_pregunta_de_otra_etapa(orquestador, proyecto, falso):
    vieja = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quiénes usan la app?")
    completar_hasta(proyecto, Etapa.PRODUCTO)  # ahora la etapa actual es Datos
    falso.agregar({"mensaje": "ok", "preguntas_resueltas": [vieja.id]})
    resultado = orquestador.turno("lo que sea")
    assert vieja.estado == EstadoPregunta.ABIERTA and vieja.respuesta is None
    assert resultado.preguntas_resueltas == []


def test_si_cierra_una_de_la_etapa_actual(orquestador, proyecto, falso):
    actual = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Cómo se llama?")
    falso.agregar({"mensaje": "ok", "preguntas_resueltas": [actual.id]})
    orquestador.turno("Se llama Presta")
    assert actual.estado == EstadoPregunta.RESPONDIDA and actual.respuesta == "Se llama Presta"


def test_en_la_revision_cierra_de_cualquier_etapa(orquestador, proyecto, falso):
    vieja = proyecto.agregar_pregunta(etapa=Etapa.DATOS, texto="¿Se guarda el historial?")
    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    falso.agregar({"mensaje": "ok", "preguntas_resueltas": [vieja.id]})
    orquestador.turno("Sí, se guarda")
    assert vieja.estado == EstadoPregunta.RESPONDIDA
