"""T129: las preguntas de cobertura de Producto las formula la IA, no una plantilla.

Pedido de Nico (21-11): «¿la IA está guardando respuestas preestablecidas para ciertas preguntas? Debería ser
capaz de formular las preguntas y entender las respuestas». El programa solo decide QUÉ falta; la pregunta, sus
opciones y su orientación las escribe la IA:
1. En el turno: lo siguiente que falta viaja en el contexto («siguiente_falta»).
2. Si la fila igual queda vacía: una consulta corta («consulta_cobertura»), que también puede decir que una
   respuesta anterior ya contesta la falta.
3. Si la consulta falla o viene vacía: una pregunta de respaldo única para cualquier falta.

Con productos de rubros distintos (taller mecánico, banco de alimentos, food truck) para no ajustarse a uno.
"""

from __future__ import annotations

import json

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, cobertura
from ideator.orquestador.orquestador import MAX_CONSULTAS_COBERTURA
from ideator.prompts.constructor import construir_sistema, contexto_proyecto
from ideator.proveedores import ProveedorFalso

RUBROS = {
    "taller": ("Turnos para un taller mecánico: los clientes piden hora para su auto.", "¿Desde dónde pedirán hora los clientes del taller?"),
    "voluntarios": ("Turnos de voluntarios para un banco de alimentos.", "¿Desde dónde se inscribirán los voluntarios en un turno?"),
    "food_truck": ("Inventario de ingredientes para un food truck.", "¿Dónde anotarás lo que se gasta en cada jornada del food truck?"),
}
BASE = {
    "problema": "Hoy se coordina a mano y se pierden datos.",
    "usuarios": [{"id": "U-01", "nombre": "Encargado", "descripcion": "Usa lo principal."}],
    "contexto": "Durante la jornada de trabajo.",
}


def _orquestador(idea: str, artefacto: dict | None = None):
    proyecto = Proyecto.nuevo("Proyecto", idea)
    falso = ProveedorFalso()
    if artefacto is not None:
        proyecto.guardar_artefacto(Etapa.PRODUCTO, dict(artefacto), "prueba")
    return proyecto, falso, Orquestador(proyecto, falso, max_reintentos=1)


def _formulada(texto: str, **extra) -> dict:
    return {"pregunta": {"texto": texto, "bloqueante": False, **extra}}


# ---------------------------------------------------------------------------
# 1. En el turno: «siguiente_falta» en el contexto
# ---------------------------------------------------------------------------


def test_el_contexto_trae_lo_siguiente_que_falta_con_su_campo():
    proyecto, _, _ = _orquestador("idea", BASE)
    falta = contexto_proyecto(proyecto, Etapa.PRODUCTO)["siguiente_falta"]
    assert falta == {"campo": "plataformas", "que_falta": "dónde se usará el producto"}


def test_el_prompt_pide_preguntarlo_con_sus_palabras():
    sistema = construir_sistema(Etapa.PRODUCTO)
    assert '"siguiente_falta"' in sistema and "escrita por ti para este producto" in sistema


def test_no_se_pide_lo_que_ya_tiene_una_pregunta_abierta():
    proyecto, _, _ = _orquestador("idea", BASE)
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Desde dónde?", bloqueante=False, campo_afectado="plataformas")
    assert contexto_proyecto(proyecto, Etapa.PRODUCTO)["siguiente_falta"]["campo"] == "resultados_esperados"


def test_sin_cupo_no_se_pide_nada():
    proyecto, _, _ = _orquestador("idea", BASE)
    for i in range(3):
        proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=f"¿Pregunta {i}?", bloqueante=False)
    assert "siguiente_falta" not in contexto_proyecto(proyecto, Etapa.PRODUCTO)


def test_en_otras_etapas_no_va(proyecto_completo):
    assert "siguiente_falta" not in contexto_proyecto(proyecto_completo, Etapa.DATOS)


# ---------------------------------------------------------------------------
# 2. La consulta corta
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rubro", list(RUBROS))
def test_la_pregunta_la_escribe_la_ia_con_las_palabras_del_producto(rubro):
    idea, texto = RUBROS[rubro]
    proyecto, falso, orq = _orquestador(idea, BASE)
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura(_formulada(
        texto, opciones=["Celular", "Computador"], campo_afectado="plataforma", motivo="Cambia cómo se construye.",
        sugerencia="Lo habitual es partir con una sola plataforma.",
    ))
    [nueva] = orq.turno("Eso es todo por ahora.").preguntas_nuevas
    assert nueva.texto == texto and nueva.opciones == ["Celular", "Computador"]
    assert nueva.campo_afectado == "plataformas"  # el de la falta, aunque la IA escriba otro
    assert nueva.sugerencia == "Lo habitual es partir con una sola plataforma."
    assert cobertura.es_de_respaldo(nueva, proyecto)
    # La consulta lleva la idea, la falta y nada de plantillas.
    [consulta] = falso.llamadas_cobertura
    contenido = json.loads(consulta["mensajes"][-1]["content"].split("CONTEXTO (JSON):\n", 1)[1])
    assert contenido["idea_inicial"] == idea
    assert contenido["falta"] == {"campo": "plataformas", "que_falta": "dónde se usará el producto"}
    assert "Tiene una API oficial" not in consulta["sistema"]


def test_la_consulta_es_corta():
    proyecto, falso, orq = _orquestador(RUBROS["taller"][0], BASE)
    falso.agregar({"mensaje": "Anotado."})
    orq.turno("Eso es todo.")
    # T137 (error 13): la IA respondió sin pregunta, así que sale la de respaldo y una segunda consulta corta pide
    # solo su orientación.
    consulta, orientacion = falso.llamadas_cobertura
    [turno] = falso.llamadas
    for c in (consulta, orientacion):
        largo = len(c["sistema"]) + len(c["mensajes"][-1]["content"])
        assert largo < (len(turno["sistema"]) + len(turno["mensajes"][-1]["content"])) / 4
    assert "sin_orientacion" in orientacion["mensajes"][-1]["content"] and '"falta"' not in orientacion["mensajes"][-1]["content"]
    medida = [ll for ll in orq.llamadas if ll.get("esquema") == "consulta_cobertura"]
    assert len(medida) == 2 and all(m["agente"] == "entrevistador" for m in medida)


def test_si_la_ia_ya_pregunto_en_el_turno_no_hay_consulta():
    proyecto, falso, orq = _orquestador("idea", BASE)
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{
        "texto": "¿Desde dónde?", "bloqueante": False, "campo_afectado": "plataformas", "sugerencia": "Lo habitual es…",
    }]})
    orq.turno("Hola")
    assert falso.llamadas_cobertura == []


def test_si_la_ia_dice_que_ya_se_respondio_no_se_pregunta_y_se_guarda():
    proyecto, falso, orq = _orquestador(RUBROS["voluntarios"][0], BASE)
    previa = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Cómo se enteran de los turnos?", bloqueante=False)
    previa.estado, previa.respuesta = EstadoPregunta.RESPONDIDA, "Por el celular, en el grupo"
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura({"ya_respondida_en": previa.id}, _formulada("¿Cómo sabrás que funciona?"))
    resultado = orq.turno("Nada más.")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["plataformas"] == ["Por el celular, en el grupo"]
    assert "plataformas" in resultado.campos_cambiados
    [nueva] = resultado.preguntas_nuevas
    assert nueva.campo_afectado == "resultados_esperados" and nueva.texto == "¿Cómo sabrás que funciona?"


def test_con_un_campo_de_varias_partes_no_se_guarda_pero_tampoco_se_repregunta():
    artefacto = {k: v for k, v in BASE.items() if k != "usuarios"}
    proyecto, falso, orq = _orquestador("idea", artefacto)
    previa = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Para quién es?", bloqueante=False)
    previa.estado, previa.respuesta = EstadoPregunta.RESPONDIDA, "Para los clientes y el mecánico"
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura({"ya_respondida_en": previa.id})
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("usuarios")
    assert nueva.campo_afectado != "usuarios"
    assert cobertura.siguiente_falta(proyecto) is None or cobertura.siguiente_falta(proyecto).campo != "usuarios"


def test_no_se_da_por_respondida_con_un_no_se():
    proyecto, falso, orq = _orquestador("idea", BASE)
    previa = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Desde dónde?", bloqueante=False)
    previa.estado, previa.respuesta = EstadoPregunta.RESPONDIDA, "No sé todavía"
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura({"ya_respondida_en": previa.id})
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert nueva.campo_afectado == "plataformas"


def test_como_maximo_dos_consultas_por_turno():
    proyecto, falso, orq = _orquestador("idea", BASE)
    previa = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Algo?", bloqueante=False)
    previa.estado, previa.respuesta = EstadoPregunta.RESPONDIDA, "Una respuesta concreta"
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura(*[{"ya_respondida_en": previa.id}] * 5)
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert len(falso.llamadas_cobertura) == MAX_CONSULTAS_COBERTURA == 2
    assert nueva.texto.startswith("¿Me cuentas")  # la tercera falta sale con la de respaldo


def test_una_pregunta_repetida_se_cambia_por_la_de_respaldo():
    proyecto, falso, orq = _orquestador("idea", BASE)
    previa = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Desde dónde lo usarán?", bloqueante=False, campo_afectado="contexto")
    previa.estado, previa.respuesta = EstadoPregunta.RESPONDIDA, "En la calle"
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura(_formulada("¿Desde dónde lo usarán?"))
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert nueva.texto == "¿Me cuentas dónde se usará el producto?"
    assert "pregunta_repetida" in [e.accion for e in proyecto.auditoria]


def test_se_deja_una_sola_interrogacion():
    proyecto, falso, orq = _orquestador("idea", BASE)
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura(_formulada("¿Desde dónde lo usarán? ¿Celular, computador o ambos?"))
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert nueva.texto == "¿Desde dónde lo usarán?"


# ---------------------------------------------------------------------------
# 3. Si la consulta falla o viene vacía
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("respuesta", ["{}", "no es JSON", '{"pregunta": {"texto": "   ", "bloqueante": false}}', '{"pregunta": null}'])
def test_respaldo_generico_si_la_consulta_no_sirve(respuesta):
    proyecto, falso, orq = _orquestador("idea", BASE)
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura(respuesta)
    [nueva] = orq.turno("Nada más.").preguntas_nuevas
    assert nueva.texto == "¿Me cuentas dónde se usará el producto?"
    assert nueva.opciones == [] and nueva.sugerencia is None and not nueva.bloqueante
    assert nueva.campo_afectado == "plataformas"


def test_si_el_proveedor_falla_el_turno_no_se_pierde():
    class SeCae(ProveedorFalso):
        def generar_json(self, sistema, mensajes, esquema, nombre_esquema):
            if nombre_esquema == "consulta_cobertura":
                raise RuntimeError("se cortó la conexión")
            return super().generar_json(sistema, mensajes, esquema, nombre_esquema)

    proyecto = Proyecto.nuevo("Proyecto", "idea")
    proyecto.guardar_artefacto(Etapa.PRODUCTO, dict(BASE), "prueba")
    falso = SeCae([{"mensaje": "Anotado.", "cambios": [{"campo": "nombre_producto", "valor": "Turnero", "respaldo": "Turnero"}]}])
    resultado = Orquestador(proyecto, falso).turno("Se llama Turnero")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["nombre_producto"] == "Turnero"
    assert [q.campo_afectado for q in resultado.preguntas_nuevas] == ["plataformas"]
    assert "consulta_cobertura_fallida" in [e.accion for e in proyecto.auditoria]


def test_la_cobertura_sigue_sin_loops_ni_repeticiones():
    """Con una IA que nunca formula ni registra, cada falta sale una vez y la conversación termina (T107)."""
    proyecto, falso, orq = _orquestador("idea", BASE)
    falso.agregar({"mensaje": "Hola."})
    orq.turno("Hola")
    vistas = []
    for _ in range(30):
        actual = orq.en_pantalla()
        if actual is None:
            break
        vistas.append(actual.campo_afectado)
        falso.agregar({"mensaje": "Anotado."})
        orq.responder(actual.id, "Algo concreto")
    else:
        pytest.fail("no terminó")
    assert len(vistas) == len(set(vistas))


def test_no_dice_registro_y_no_registro_del_mismo_campo_con_otro_nombre():
    """Corrida 2 de T129: la IA mandó el cambio como «nombre»; se descartaba y el programa guardaba la respuesta en
    nombre_producto, y el chat mostraba «Registró: nombre_producto» y «No pudo registrar: nombre» juntos."""
    proyecto, falso, orq = _orquestador("idea", BASE)
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Qué nombre le pondrías?", bloqueante=False, campo_afectado="nombre")
    falso.agregar({"mensaje": "Perfecto.", "cambios": [{"campo": "nombre", "valor": "Manos al Sábado", "respaldo": "Manos al Sábado"}]})
    resultado = orq.responder(pregunta.id, "Manos al Sábado")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["nombre_producto"] == "Manos al Sábado"
    assert "nombre_producto" in resultado.campos_cambiados
    assert not [d for d in resultado.campos_descartados if d.startswith("nombre")]


def test_el_mensaje_no_anuncia_una_contradiccion_que_se_descarto():
    proyecto, falso, orq = _orquestador("idea", BASE)
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Algo?", bloqueante=False)
    falso.agregar({"mensaje": "Registré eso. Te dejo una pregunta para confirmarlo.", "contradicciones": [{"descripcion": "Algo choca."}]})
    resultado = orq.turno("Otra cosa")
    assert resultado.contradicciones == [] and "Te dejo una pregunta" not in resultado.mensaje
