"""T87: la auditoría final pregunta poco, en lenguaje de usuario, y cierra lo técnico con supuestos.

Caso real (prueba de Nico con Claude, 17-11-2026): «¿Qué semillas y comportamiento ante robots.txt se
usan?», con opciones «Semillas de ejemplo (2 farmacias, ~20 sucursales, ~30 remedios)...».
"""

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.orquestador.lenguaje import (
    MAX_PREGUNTAS_AUDITORIA,
    MAX_PREGUNTAS_AUDITORIA_TOTAL,
    es_tecnica,
    supuesto_de_vacio,
)
from ideator.preparacion import preguntas_de_la_revision, problemas_para_generar
from ideator.prompts.textos import ETAPAS, SISTEMA_PREPARACION

SEMILLAS = {
    "etapa": "datos",
    "descripcion": "Faltan los datos iniciales de farmacias y sucursales para desarrollo.",
    "pregunta": "¿Qué semillas y comportamiento ante robots.txt se usan?",
    "opciones": [
        "Semillas de ejemplo (2 farmacias, ~20 sucursales, ~30 remedios); si robots.txt prohíbe, se omite",
        "Sin semillas de sucursales",
    ],
    "bloqueante": True,
    "sugerencia": "Semillas de ejemplo para desarrollo y registrar el fallo si robots.txt lo prohíbe.",
}


def _vacio(numero: int, **cambios) -> dict:
    vacio = {
        "etapa": "producto",
        "descripcion": f"Falta decidir el caso {numero}.",
        "pregunta": f"¿Qué ve la persona en el caso {numero}?",
        "opciones": ["Un aviso", "Nada"],
    }
    vacio.update(cambios)
    return vacio


def test_detecta_detalles_tecnicos():
    assert es_tecnica(SEMILLAS["pregunta"])
    assert es_tecnica("¿Cómo se pagina?", ["Con pagina_exactos y pagina_bioequivalentes"])
    assert es_tecnica("¿Se agrega `registro_isp` a remedio?")
    assert es_tecnica("¿Qué variable de entorno guarda la dirección?")
    assert es_tecnica("¿Qué devuelve EP-03 si falla?")
    assert not es_tecnica("¿Qué ve la persona si no hay farmacias cerca?", ["Un aviso", "La lista vacía"])
    assert not es_tecnica("¿Quién puede borrar un proyecto?", ["Solo el dueño", "Cualquiera del equipo"])


def test_la_pregunta_tecnica_queda_como_supuesto(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Queda poco.", "vacios": [SEMILLAS]})
    resultado = orquestador.preparar()
    assert resultado.preguntas_nuevas == []
    assert not any("robots" in p.texto for p in proyecto_completo.preguntas)
    [supuesto] = resultado.supuestos_nuevos
    assert supuesto.etapa == Etapa.REVISION
    assert supuesto.texto.startswith("Faltan los datos iniciales")
    assert "Se asume: Semillas de ejemplo para desarrollo" in supuesto.texto
    assert any(e.accion == "vacio_como_supuesto" for e in proyecto_completo.auditoria)
    # No bloquea la generación: lo técnico no es una decisión del usuario.
    assert problemas_para_generar(proyecto_completo) == []


def test_los_supuestos_del_auditor_se_registran(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Listo.", "supuestos": ["Paginación: cada lista avanza por separado."]})
    resultado = orquestador.preparar()
    assert [s.texto for s in resultado.supuestos_nuevos] == ["Paginación: cada lista avanza por separado."]
    # Volver a auditar no duplica el supuesto.
    falso.agregar({"mensaje": "Listo.", "supuestos": ["Paginación: cada lista avanza por separado."]})
    proyecto_completo.preparacion_en_version = None  # como si se hubiera reabierto una etapa
    assert orquestador.preparar().supuestos_nuevos == []


def test_tope_de_preguntas_por_auditoria(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Varias.", "vacios": [_vacio(n) for n in range(1, 6)]})
    resultado = orquestador.preparar()
    assert len(resultado.preguntas_nuevas) == MAX_PREGUNTAS_AUDITORIA
    # Lo que pasa del tope se cierra con un supuesto (la primera opción, si no hay sugerencia).
    assert len(resultado.supuestos_nuevos) == 5 - MAX_PREGUNTAS_AUDITORIA
    assert all("Se asume: Un aviso." in s.texto for s in resultado.supuestos_nuevos)


def test_tope_total_entre_auditorias(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Varias.", "vacios": [_vacio(n) for n in range(1, 4)]})
    orquestador.preparar()
    falso.agregar({"mensaje": "Más.", "vacios": [_vacio(n) for n in range(4, 8)]})
    proyecto_completo.preparacion_en_version = None  # como si se hubiera reabierto una etapa
    resultado = orquestador.preparar()
    assert len(resultado.preguntas_nuevas) == MAX_PREGUNTAS_AUDITORIA_TOTAL - MAX_PREGUNTAS_AUDITORIA
    assert len(resultado.supuestos_nuevos) == 4 - len(resultado.preguntas_nuevas)


def test_bloqueantes_primero_y_solo_una(orquestador, proyecto_completo, falso):
    vacios = [_vacio(1), _vacio(2), _vacio(3, bloqueante=True), _vacio(4, bloqueante=True), _vacio(5)]
    falso.agregar({"mensaje": "Varias.", "vacios": vacios})
    nuevas = orquestador.preparar().preguntas_nuevas
    assert [p.texto for p in nuevas] == [
        "¿Qué ve la persona en el caso 3?", "¿Qué ve la persona en el caso 4?", "¿Qué ve la persona en el caso 1?",
    ]
    assert [p.bloqueante for p in nuevas] == [True, False, False]


def test_la_pregunta_queda_en_una_sola_interrogacion(orquestador, proyecto_completo, falso):
    falso.agregar({"mensaje": "Una.", "vacios": [_vacio(1, pregunta="¿Qué ve la persona? ¿Y si además no hay red?")]})
    [pregunta] = orquestador.preparar().preguntas_nuevas
    assert pregunta.texto == "¿Qué ve la persona?"


def test_en_la_revision_la_ia_no_pregunta_detalles_tecnicos(orquestador, proyecto_completo, falso):
    falso.agregar({
        "mensaje": "Listo: cada lista carga más resultados por separado.",
        "preguntas_nuevas": [
            {
                "texto": "¿Qué nombres llevan los parámetros de paginación?",
                "opciones": ["pagina_exactos y pagina_bioequivalentes"],
                "motivo": "Falta el nombre de los parámetros.",
                "bloqueante": False,
            },
            {"texto": "¿Quién puede ver el historial de precios?", "opciones": ["Todos", "Nadie"], "bloqueante": False},
        ],
    })
    resultado = orquestador.turno("Que cada lista avance por separado.")
    assert [p.texto for p in resultado.preguntas_nuevas] == ["¿Quién puede ver el historial de precios?"]
    [supuesto] = resultado.supuestos_nuevos
    assert supuesto.texto == "Falta el nombre de los parámetros. Se asume: pagina_exactos y pagina_bioequivalentes."
    assert all(p.estado == EstadoPregunta.ABIERTA for p in resultado.preguntas_nuevas)


def test_fuera_de_la_revision_no_cambia_nada(orquestador, proyecto, falso):
    """Las etapas Datos y API pueden seguir preguntando con su vocabulario: el filtro es solo de la Revisión."""
    falso.agregar({
        "mensaje": "Una pregunta.",
        "preguntas_nuevas": [{"texto": "¿Se guarda el historial de precios en una columna aparte?", "campo_afectado": "problema", "bloqueante": False}],
    })
    resultado = orquestador.turno("Hola")
    assert len(resultado.preguntas_nuevas) == 1


def test_supuesto_sin_sugerencia_ni_opciones():
    assert supuesto_de_vacio("Falta el formato", None, []) == (
        "Falta el formato. Se asume: Se usa la convención habitual para un proyecto así."
    )


def test_los_prompts_piden_lenguaje_de_usuario():
    assert '"supuestos"' in SISTEMA_PREPARACION
    assert "Como máximo 3" in SISTEMA_PREPARACION
    assert "robots.txt" in SISTEMA_PREPARACION
    guia = ETAPAS[Etapa.REVISION]["guia"]
    assert "lenguaje de" in guia and "supuestos_nuevos" in guia


# ---------------------------------------------------------------------------------------------------
# Sin loop: auditar → responder → auditar → ... (pedido de Nico, 17-11-2026)
# ---------------------------------------------------------------------------------------------------


def _llamadas_de_auditoria(falso) -> int:
    return sum(1 for llamada in falso.llamadas if llamada["nombre_esquema"] == "respuesta_preparacion")


def test_flujo_completo_sin_loop(orquestador, proyecto_completo, falso, tmp_path):
    vacios = [_vacio(1, bloqueante=True), _vacio(2), _vacio(3), _vacio(4)]
    falso.agregar({"mensaje": "Te quedan pocas decisiones.", "vacios": vacios})
    primera = orquestador.preparar()
    assert len(primera.preguntas_nuevas) == 3 and len(primera.supuestos_nuevos) == 1
    assert problemas_para_generar(proyecto_completo) != []  # la bloqueante hay que responderla

    # Cada respuesta cambia el proyecto e intenta abrir otra pregunta, como hacía la IA en la prueba real.
    for numero, pregunta in enumerate(primera.preguntas_nuevas[:2], start=10):
        falso.agregar({
            "mensaje": "Listo.",
            "cambios": [{"etapa": "producto", "campo": "riesgos", "respaldo": "Un aviso", "valor": [f"Riesgo {numero}"]}],
            "preguntas_nuevas": [{"texto": f"¿Qué pasa en el caso {numero}?", "bloqueante": False, "opciones": ["Nada"]}],
        })
        orquestador.responder(pregunta.id, "Un aviso")
        # Responder no invalida la auditoría.
        assert not any("/preparar" in p for p in problemas_para_generar(proyecto_completo))

    # Las preguntas de la Revisión no pasan del tope total: lo demás quedó como supuesto.
    assert len(preguntas_de_la_revision(proyecto_completo)) <= MAX_PREGUNTAS_AUDITORIA_TOTAL
    assert problemas_para_generar(proyecto_completo) == []

    # Ejecutar la auditoría otra vez (y otra) no llama a la IA ni agrega preguntas.
    for _ in range(3):
        falso.agregar({"mensaje": "Más vacíos.", "vacios": [_vacio(n) for n in range(20, 25)]})
        otra = orquestador.preparar()
        assert otra.preguntas_nuevas == [] and "ya se hizo" in otra.mensaje
        falso.respuestas.clear()
    assert _llamadas_de_auditoria(falso) == 1

    # Al generar, lo que quedó sin responder pasa a supuesto declarado y aparece en los documentos.
    abiertas = [p for p in preguntas_de_la_revision(proyecto_completo) if p.estado == EstadoPregunta.ABIERTA]
    assert abiertas
    rutas = orquestador.generar(str(tmp_path))
    assert all(p.estado == EstadoPregunta.DESCARTADA for p in abiertas)
    especificacion = next(r for r in rutas if r.name == "especificacion-producto.md").read_text(encoding="utf-8")
    assert "Se asume: Un aviso." in especificacion


def test_la_reverificacion_si_pide_lo_que_los_documentos_necesitan(orquestador, proyecto_completo):
    orquestador.preparar()
    artefacto = dict(proyecto_completo.etapas[Etapa.PRODUCTO].artefacto, resumen=None)
    proyecto_completo.guardar_artefacto(Etapa.PRODUCTO, artefacto, "prueba")
    resultado = orquestador.preparar()
    assert [p.bloqueante for p in resultado.preguntas_nuevas] == [True]
    assert "Falta completar un dato" in resultado.mensaje


def test_tope_total_tambien_en_la_conversacion(orquestador, proyecto_completo, falso):
    for numero in range(MAX_PREGUNTAS_AUDITORIA_TOTAL):
        pregunta = proyecto_completo.agregar_pregunta(etapa=Etapa.REVISION, texto=f"¿Caso {numero}?", origen="preparacion")
        pregunta.estado = EstadoPregunta.RESPONDIDA
    falso.agregar({
        "mensaje": "Listo.",
        "preguntas_nuevas": [{"texto": "¿Quién puede ver el historial?", "bloqueante": False, "opciones": ["Todos"]}],
    })
    resultado = orquestador.turno("Sigamos.")
    assert resultado.preguntas_nuevas == []
    assert [s.texto for s in resultado.supuestos_nuevos] == ["¿Quién puede ver el historial? Se asume: Todos."]
