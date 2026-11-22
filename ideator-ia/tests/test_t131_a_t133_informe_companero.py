"""T131, T132 y T133: fallas del informe de un compañero que probó ThinkIT (21-11, proyecto EventoTruck).

T132. 1) La IA dijo «registré el nombre, el resumen, el problema y el contexto» y en «Lo definido» los cuatro
seguían vacíos; «Para aprobar» pedía el nombre del producto aunque el proyecto ya se llamaba EventoTruck.
2) La pregunta «¿Necesitan crear una cuenta?» no decía de quién hablaba (había organizadores y dueños).
T133. La IA quitó dos objetivos de un tipo de usuario sin que nadie lo pidiera.

Los casos son de rubros distintos a propósito: lo que se prueba es la forma, no el contenido.
"""

from __future__ import annotations

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador import Orquestador, cola
from ideator.orquestador.completitud import MENSAJE_SIN_REGISTRO, afirma_registro, quitar_registro_no_hecho
from ideator.orquestador.conservar import mantener_lo_definido
from ideator.orquestador.respaldo import esta_respaldado, textos_del_usuario
from ideator.prompts.textos import PRIORIDADES_PRODUCTO, REGLAS_COMUNES, SISTEMA_INICIO
from ideator.proveedores import ProveedorFalso


# ---------------------------------------------------------------------------
# T132 · «Registré…» solo si algo quedó guardado
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("oracion", [
    "Registré el nombre, el resumen, el problema y el contexto.",
    "He registrado que los organizadores no necesitan cuenta.",
    "Anoté que la app es solo web.",
    "Quedó registrado que el pago es en efectivo.",
    "Actualicé los objetivos de los dueños.",
])
def test_frases_que_dicen_que_se_registro_algo(oracion):
    assert afirma_registro(oracion)


@pytest.mark.parametrize("oracion", [
    "Agregué una pregunta sobre los pagos.",  # habla de la fila, no de lo definido
    "Entiendo que quieres reservar food trucks para eventos.",
    "¿Te parece bien empezar por los usuarios?",
])
def test_frases_que_no_hablan_de_registrar(oracion):
    assert not afirma_registro(oracion)


def test_si_se_guardo_algo_el_mensaje_no_se_toca():
    texto = "Registré el resumen. Sigamos."
    assert quitar_registro_no_hecho(texto, hubo_cambios=True) == (texto, [])


def test_si_no_se_guardo_nada_se_quita_solo_la_afirmacion():
    texto, quitadas = quitar_registro_no_hecho("Hola, entiendo la idea. Registré el nombre y el contexto.", False)
    assert texto == "Hola, entiendo la idea."
    assert quitadas == ["Registré el nombre y el contexto."]


def test_primer_turno_con_todo_descartado_no_dice_que_registro():
    """El caso del informe: los cuatro cambios citan algo que no está en la idea y se descartan."""
    proyecto = Proyecto.nuevo("Huerto", "Una app para que los vecinos se repartan las tareas del huerto comunitario.")
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "¡Hola! Registré el nombre, el resumen, el problema y el contexto.",
        "cambios": [
            {"campo": "resumen", "respaldo": "una red social de jardinería", "valor": "Red social"},
            {"campo": "contexto", "respaldo": "en Valparaíso", "valor": "Valparaíso"},
        ],
        "preguntas_nuevas": [{"texto": "¿Quiénes usarán la app?", "bloqueante": False}],
    })
    resultado = Orquestador(proyecto, falso).iniciar()
    assert resultado.campos_cambiados == []
    assert "Registré" not in resultado.mensaje
    assert proyecto.mensajes[-1].contenido == resultado.mensaje
    assert any(e.accion == "afirmacion_quitada" for e in proyecto.auditoria)


def test_si_no_queda_nada_del_mensaje_se_dice_la_verdad():
    proyecto = Proyecto.nuevo("Huerto", "App para repartir tareas del huerto.")
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "Registré todo.",
        "cambios": [{"campo": "contexto", "respaldo": "Valparaíso", "valor": "Valparaíso"}],
        "preguntas_nuevas": [{"texto": "¿Quiénes usarán la app?", "bloqueante": False}],
    })
    resultado = Orquestador(proyecto, falso).iniciar()
    assert resultado.mensaje == MENSAJE_SIN_REGISTRO


# ---------------------------------------------------------------------------
# T132 · el nombre del proyecto lo escribió el equipo
# ---------------------------------------------------------------------------


def test_el_nombre_del_proyecto_respalda_el_nombre_del_producto():
    proyecto = Proyecto.nuevo("EventoTruck", "Reservar food trucks para eventos en Santiago.")
    assert esta_respaldado("EventoTruck", textos_del_usuario(proyecto, None))


def test_primer_turno_registra_el_nombre_citando_el_nombre_del_proyecto():
    proyecto = Proyecto.nuevo("Taller Ruta 5", "Pedir hora en un taller mecánico sin llamar por teléfono.")
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "Hola. Registré el nombre.",
        "cambios": [{"campo": "nombre_producto", "respaldo": "Taller Ruta 5", "valor": "Taller Ruta 5"}],
        "preguntas_nuevas": [{"texto": "¿Quiénes piden hora?", "bloqueante": False}],
    })
    resultado = Orquestador(proyecto, falso).iniciar()
    assert resultado.campos_cambiados == ["nombre_producto"]
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["nombre_producto"] == "Taller Ruta 5"
    assert resultado.mensaje == "Hola. Registré el nombre."


def test_el_inicio_le_dice_a_la_ia_que_puede_usar_el_nombre_del_proyecto():
    assert '"nombre_proyecto" también lo escribió el equipo' in SISTEMA_INICIO


def test_la_pregunta_por_el_nombre_ofrece_el_del_proyecto_y_no_lo_guarda_sola():
    proyecto = Proyecto.nuevo("Banco de alimentos Norte", "Coordinar turnos de voluntarios.")
    # Todo menos el nombre, para que la cobertura pregunte por él.
    from conftest import PRODUCTO

    proyecto.etapas[Etapa.PRODUCTO].artefacto = {**PRODUCTO, "nombre_producto": None}
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Entendido."})
    orq = Orquestador(proyecto, falso)
    resultado = orq.turno("Los voluntarios se inscriben solos.")
    nombre = [q for q in resultado.preguntas_nuevas if q.campo_afectado == "nombre_producto"]
    assert nombre and nombre[0].opciones[0] == "Banco de alimentos Norte"
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto.get("nombre_producto") is None
    # Elegir la opción lo deja guardado (T128, opción elegida).
    falso.agregar({"mensaje": "Listo."})
    orq.responder(nombre[0].id, "Banco de alimentos Norte")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["nombre_producto"] == "Banco de alimentos Norte"


# ---------------------------------------------------------------------------
# T132 · preguntas que nombran al tipo de usuario
# ---------------------------------------------------------------------------


def test_las_reglas_piden_nombrar_al_tipo_de_usuario():
    assert "nombra en la pregunta de qué tipo de usuario hablas" in REGLAS_COMUNES
    assert "pregúntalo por cada tipo y nómbralo" in PRIORIDADES_PRODUCTO


def test_las_reglas_piden_que_el_valor_no_contradiga_la_cita():
    assert 'El "valor" de un cambio dice lo mismo que su "respaldo", nunca lo contrario' in REGLAS_COMUNES
    assert "decirlo solo en \"mensaje\" no lo corrige" in REGLAS_COMUNES


# ---------------------------------------------------------------------------
# T133 · lo definido no se borra sin pedirlo
# ---------------------------------------------------------------------------

USUARIOS = [
    {"id": "U-01", "nombre": "Organizador", "descripcion": "Arma un evento",
     "objetivos": ["Encontrar un proveedor", "Gestionar sus reservas"]},
    {"id": "U-02", "nombre": "Dueño", "descripcion": "Ofrece su servicio",
     "objetivos": ["Publicar su oferta", "Confirmar o rechazar reservas"]},
]


def _cambio(campo, valor):
    return Cambio(campo=campo, valor=valor, respaldo="x")


def test_los_objetivos_que_la_ia_olvido_se_mantienen():
    nuevos = [
        {"id": "U-01", "nombre": "Organizador", "descripcion": "Arma un evento", "objetivos": ["Encontrar un proveedor"]},
        {"id": "U-02", "nombre": "Dueño", "descripcion": "Ofrece su servicio", "objetivos": ["Publicar su oferta"]},
    ]
    cambios, avisos = mantener_lo_definido({"usuarios": USUARIOS}, [_cambio("usuarios", nuevos)], "Los dueños pagan una comisión.")
    valor = cambios[0].valor
    assert valor[0]["objetivos"] == ["Encontrar un proveedor", "Gestionar sus reservas"]
    assert valor[1]["objetivos"] == ["Publicar su oferta", "Confirmar o rechazar reservas"]
    assert len(avisos) == 2 and all("porque no pediste quitarlo" in a for a in avisos)


def test_un_tipo_de_usuario_olvidado_se_mantiene():
    cambios, avisos = mantener_lo_definido({"usuarios": USUARIOS}, [_cambio("usuarios", USUARIOS[:1])], "Ok.")
    assert [u["id"] for u in cambios[0].valor] == ["U-01", "U-02"]
    assert avisos == ["usuarios: se mantuvo «Dueño» porque no pediste quitarlo"]


@pytest.mark.parametrize("mensaje", [
    "Quita el objetivo de gestionar reservas.",
    "Solo web, la app nativa no va.",
    "En vez de eso, que los dueños solo publiquen su oferta.",
    "Ya no hace falta eso.",
])
def test_si_el_usuario_pide_quitar_o_cambiar_se_respeta_lo_que_hizo_la_ia(mensaje):
    nuevos = [{"id": "U-01", "nombre": "Organizador", "objetivos": ["Encontrar un proveedor"]}]
    cambios, avisos = mantener_lo_definido({"usuarios": USUARIOS}, [_cambio("usuarios", nuevos)], mensaje)
    assert cambios[0].valor == nuevos and avisos == []


def test_si_el_usuario_habla_de_ese_elemento_se_puede_quitar():
    cambios, avisos = mantener_lo_definido(
        {"plataformas": ["web", "Android", "iOS"]}, [_cambio("plataformas", ["web"])], "Android e iOS para después."
    )
    assert cambios[0].valor == ["web"] and avisos == []


def test_un_texto_reescrito_no_se_duplica():
    cambios, avisos = mantener_lo_definido(
        {"mvp_incluye": ["Buscar food trucks por fecha"]},
        [_cambio("mvp_incluye", ["Buscar food trucks disponibles por fecha", "Reservar"])],
        "Y también reservar.",
    )
    assert cambios[0].valor == ["Buscar food trucks disponibles por fecha", "Reservar"] and avisos == []


def test_agregar_con_mas_y_campos_de_texto_no_se_tocan():
    cambios = [_cambio("mvp_incluye+", ["Pagar"]), _cambio("resumen", "Otro resumen")]
    salida, avisos = mantener_lo_definido({"mvp_incluye": ["Buscar"], "resumen": "Uno"}, cambios, "Ok")
    assert salida == cambios and avisos == []


def test_en_un_turno_lo_mantenido_queda_guardado_y_avisado(orquestador, proyecto, falso):
    proyecto.guardar_artefacto(Etapa.PRODUCTO, {"usuarios": USUARIOS}, "prueba")
    falso.agregar({
        "mensaje": "Registré que los dueños pagan una comisión.",
        "cambios": [{"campo": "usuarios", "respaldo": "los dueños pagan una comisión", "valor": [
            {"id": "U-01", "nombre": "Organizador", "objetivos": ["Encontrar un proveedor"]},
            {"id": "U-02", "nombre": "Dueño", "descripcion": "Paga una comisión", "objetivos": ["Publicar su oferta"]},
        ]}],
    })
    resultado = orquestador.turno("Los dueños pagan una comisión por reserva.")
    usuarios = proyecto.etapas[Etapa.PRODUCTO].artefacto["usuarios"]
    assert usuarios[0]["objetivos"] == ["Encontrar un proveedor", "Gestionar sus reservas"]
    assert usuarios[1]["descripcion"] == "Paga una comisión"
    assert "Confirmar o rechazar reservas" in usuarios[1]["objetivos"]
    assert any("se mantuvo «Gestionar sus reservas»" in d for d in resultado.campos_descartados)


# ---------------------------------------------------------------------------
# T131 · lo que quedó guardado, con su valor y en palabras de la persona
# ---------------------------------------------------------------------------


def test_el_turno_trae_lo_que_quedo_guardado_con_su_valor(orquestador, proyecto, falso):
    falso.agregar({
        "mensaje": "Registré que es solo web.",
        "cambios": [{"campo": "plataformas", "respaldo": "solo web", "valor": ["web"]}],
    })
    resultado = orquestador.turno("Por ahora solo web.")
    assert {"tipo": "agregado", "texto": "Plataformas: agregó «web»"} in resultado.cambios


def test_al_responder_tambien_cuenta_lo_que_guardo_el_programa(orquestador, proyecto, falso):
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Dónde ocurre?", bloqueante=False, campo_afectado="contexto")
    falso.agregar({"mensaje": "Gracias."})  # la IA no registra nada: lo guarda el programa (T127)
    resultado = orquestador.responder(pregunta.id, "En Concepción")
    assert any(c["texto"].startswith("Contexto: definió «En Concepción»") for c in resultado.cambios)


def test_sin_cambios_la_lista_va_vacia(orquestador, falso):
    falso.agregar({"mensaje": "Cuéntame más."})
    assert orquestador.turno("hola").cambios == []


def test_modificar_una_respuesta_permite_quitar_lo_que_dependia_de_ella():
    mensaje = "Respuesta a P-001 («¿Web o móvil?»): Web\n\n(Corrijo mi respuesta anterior, que era «Android». Actualiza lo que dependía de ella.)"
    cambios, avisos = mantener_lo_definido({"plataformas": ["Android"]}, [_cambio("plataformas", ["Web"])], mensaje)
    assert cambios[0].valor == ["Web"] and avisos == []
