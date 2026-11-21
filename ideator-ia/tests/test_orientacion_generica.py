"""T126 → T129: las preguntas de Producto no quedan sin orientación cuando la IA no la escribe.

Caso de Nico (21-11, Qwen 3.5 9B): P-002 «¿Quiénes van a usar esta app?» llegó sin «Orientación» ni el
botón «Usar como punto de partida». En T126 el programa ponía un texto fijo por campo, que adivinaba por
palabras clave de la pregunta. Nico pidió (T129) que la IA formule y entienda, sin respuestas guardadas: ahora
la orientación que falta la escribe la IA en la consulta corta de cobertura del mismo turno. Si esa consulta
falla, la pregunta queda sin orientación (mejor que un texto que no calza).
"""

from ideator.esquemas.comunes import Agente, Etapa
from ideator.orquestador import cobertura
from ideator.prompts.constructor import construir_sistema

P002_QWEN = {"texto": "¿Quiénes van a usar esta app?", "bloqueante": False, "motivo": "Define para quién se diseña."}
DE_LA_IA = "Lo habitual es separar a quienes buscan de quienes administran la información."


def _orientar(falso, id_pregunta="P-001", texto=DE_LA_IA):
    falso.agregar_cobertura({"orientaciones": [{"id": id_pregunta, "orientacion": texto}]})


def test_regla_5_ya_no_pide_dejarla_vacia():
    sistema = construir_sistema(Etapa.PRODUCTO, Agente.ENTREVISTADOR)
    assert "No la dejes vacía" in sistema
    assert "Déjala vacía" not in sistema


def test_sin_orientacion_la_escribe_la_ia_en_la_consulta_de_cobertura(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "Registré tu respuesta.", "preguntas_nuevas": [P002_QWEN]})
    _orientar(falso)
    [pregunta] = orquestador.turno("Encontrar la farmacia más barata con stock cerca").preguntas_nuevas
    assert pregunta.sugerencia == DE_LA_IA
    assert "orientacion_de_cobertura" in [e.accion for e in proyecto.auditoria]
    [consulta] = falso.llamadas_cobertura
    assert "¿Quiénes van a usar esta app?" in consulta["mensajes"][-1]["content"]
    assert "sin_orientacion" in consulta["mensajes"][-1]["content"]


def test_ya_no_hay_textos_fijos_por_campo():
    for nombre in ("PREGUNTAS_PRODUCTO", "orientacion_de_respaldo", "campo_por_palabras", "_PISTAS_CAMPO", "OPCIONES_ACCESO"):
        assert not hasattr(cobertura, nombre), nombre


def test_si_la_consulta_falla_queda_sin_orientacion(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [P002_QWEN]})
    falso.agregar_cobertura("esto no es JSON")
    [pregunta] = orquestador.turno("Hola").preguntas_nuevas
    assert pregunta.sugerencia is None
    assert "consulta_cobertura_fallida" in [e.accion for e in proyecto.auditoria]


def test_la_orientacion_de_la_ia_tiene_prioridad_y_no_hay_consulta(orquestador, proyecto, falso):
    propia = "Lo habitual es pensar primero en quien busca y después en quien publica la información."
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{**P002_QWEN, "sugerencia": propia}]})
    [pregunta] = orquestador.turno("Hola").preguntas_nuevas
    assert pregunta.sugerencia == propia
    assert falso.llamadas_cobertura == []  # la fila no quedó vacía y la pregunta trae orientación


def test_si_se_descarta_por_marcas_la_escribe_de_nuevo_la_ia(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{**P002_QWEN, "sugerencia": "Lo habitual es imitar a Rappi."}]})
    _orientar(falso)
    [pregunta] = orquestador.turno("Hola").preguntas_nuevas
    assert pregunta.sugerencia == DE_LA_IA
    assert "orientacion_descartada" in [e.accion for e in proyecto.auditoria]


def test_la_orientacion_de_la_consulta_tampoco_nombra_marcas(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [P002_QWEN]})
    _orientar(falso, texto="Lo habitual es hacerlo como Rappi.")
    [pregunta] = orquestador.turno("Hola").preguntas_nuevas
    assert not pregunta.sugerencia or "Rappi" not in pregunta.sugerencia


def test_el_primer_turno_tambien_la_recibe(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "Hola.", "preguntas_nuevas": [P002_QWEN]})
    _orientar(falso)
    [pregunta] = orquestador.iniciar().preguntas_nuevas
    assert pregunta.sugerencia == DE_LA_IA


def test_el_prompt_corto_del_primer_turno_tampoco_la_deja_vacia(proyecto):
    # Con T125 (primer turno con prompt propio): la misma regla de orientación.
    from ideator.orquestador.respaldo import CAMPOS_INICIO
    from ideator.prompts.constructor import construir_inicio

    sistema, _ = construir_inicio(proyecto, CAMPOS_INICIO, 3)
    assert "No la dejes vacía" in sistema and "Déjala vacía" not in sistema
