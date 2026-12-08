"""T183: una respuesta que claramente habla de otra pregunta abierta no cierra la pregunta a la que llegó."""

from ideator.esquemas.comunes import EstadoPregunta, Etapa, Pregunta
from ideator.orquestador import destino_respuesta


def _p(id_, texto, opciones=()):
    return Pregunta(id=id_, etapa=Etapa.PRODUCTO, texto=texto, opciones=list(opciones))


RESERVA = _p("P-001", "¿Con cuántos días de anticipación puede un paciente reservar una hora médica?")
NOTIF = _p("P-002", "¿Por qué canal se envían los recordatorios de las citas a los pacientes?")
TEXTO_NOTIF = "Los recordatorios de las citas se envían por correo y también por mensaje al celular del paciente"


def test_detecta_la_otra_pregunta():
    assert destino_respuesta.pregunta_de_la_que_habla(TEXTO_NOTIF, RESERVA, [RESERVA, NOTIF]) == NOTIF


def test_respuestas_normales_no_se_desvian():
    abiertas = [RESERVA, NOTIF]
    # Corta
    assert destino_respuesta.pregunta_de_la_que_habla("Cinco días", RESERVA, abiertas) is None
    # Larga, sin repetir palabras de ninguna pregunta
    assert destino_respuesta.pregunta_de_la_que_habla(
        "Como máximo una semana antes, así nadie bloquea agenda por meses enteros", RESERVA, abiertas) is None
    # Comparte tema con su propia pregunta
    assert destino_respuesta.pregunta_de_la_que_habla(
        "Hasta 5 días de anticipación, y los recordatorios de las citas llegan por correo", RESERVA, abiertas) is None
    # Elige una opción
    con_opciones = _p("P-003", "¿Qué canal?", ["Correo electrónico"])
    assert destino_respuesta.pregunta_de_la_que_habla(
        "Correo electrónico, los recordatorios de las citas se envían por correo al paciente", con_opciones,
        [con_opciones, NOTIF]) is None


def test_responder_lo_toma_como_mensaje_libre(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [
        {"texto": RESERVA.texto, "bloqueante": True}, {"texto": NOTIF.texto, "bloqueante": True}]})
    orquestador.turno("Hola")
    falso.agregar({"mensaje": "Anotado lo de los recordatorios."})
    resultado = orquestador.responder("P-001", TEXTO_NOTIF)
    assert proyecto.pregunta("P-001").estado == EstadoPregunta.ABIERTA
    assert "P-001 sigue abierta" in resultado.mensaje and "P-002" in resultado.mensaje
    assert proyecto.mensajes[-2].contenido == TEXTO_NOTIF  # sin el prefijo «Respuesta a P-001»


def test_responder_con_respuesta_normal_cierra(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [
        {"texto": RESERVA.texto, "bloqueante": True}, {"texto": NOTIF.texto, "bloqueante": True}]})
    orquestador.turno("Hola")
    falso.agregar({"mensaje": "Anotado."})
    orquestador.responder("P-001", "Hasta cinco días antes")
    assert proyecto.pregunta("P-001").estado == EstadoPregunta.RESPONDIDA
