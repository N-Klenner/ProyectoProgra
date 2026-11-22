"""T127: lo que el usuario acaba de responder no se vuelve a preguntar en Producto.

Caso de Nico (21-11, Qwen 3.5 9B): respondió «Desde el celular» a P-004, el Entrevistador escribió «Registré
que la app se usará solo en celular. Agregué preguntas sobre nombre del producto, alcance MVP y recorrido
principal.» y el programa abrió P-005 «¿Dónde se va a usar el producto?». Causas (no era falta de tokens):
1. La cita de la IA («solo celular») no estaba tal cual en la respuesta: el respaldo (T65) descartaba el cambio.
2. Si la IA no guardaba el campo (cita descartada, otro campo o sin cambio), quedaba vacío.
3. La cobertura solo reconocía `campo_afectado` escrito exacto («plataformas»), no «plataforma», vacío u otro.
4. La IA anunciaba preguntas que no mandó.

Pedido de Nico: sin overfitting a un caso. Por eso las pruebas recorren varios campos (plataformas, alcance,
contexto, nombre, usuarios) y productos de rubros distintos (peluquería, biblioteca escolar, gastos
compartidos), con la IA simulada fallando de las tres formas posibles.
"""

from __future__ import annotations

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.orquestador import Orquestador, cobertura
from ideator.orquestador.completitud import quitar_preguntas_no_hechas
from ideator.orquestador.respaldo import esta_respaldado, normalizar
from ideator.esquemas.proyecto import Proyecto
from ideator.proveedores import ProveedorFalso

BASE = {
    "problema": "Cuesta coordinar a las personas.",
    "contexto": "En el día a día.",
    "usuarios": [{"id": "U-01", "nombre": "Cliente", "descripcion": "Usa lo principal."}],
}

MENSAJE_QWEN = (
    "Registré que la app se usará solo en celular. Agregué preguntas sobre nombre del producto, alcance MVP "
    "y recorrido principal."
)


def _preparar(proyecto: Proyecto, campo_afectado, texto="¿Desde dónde van a usar la app?"):
    proyecto.guardar_artefacto(Etapa.PRODUCTO, dict(BASE), "prueba")
    for t in ("¿Qué problema quieres resolver?", "¿Quiénes la usarán?", "¿Dónde ocurre el problema?"):
        proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=t, bloqueante=False).estado = EstadoPregunta.RESPONDIDA
    return proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=texto, bloqueante=False, campo_afectado=campo_afectado)


# Las tres formas en que el modelo dejaba el campo vacío: sin cambio, cita que no calza tal cual, otro campo.
CAMBIOS_DE_LA_IA = {
    "sin_cambio": [],
    "cita_parafraseada": [{"campo": "plataformas", "valor": ["Móvil"], "respaldo": "solo celular"}],
    "otro_campo": [{"campo": "restricciones", "valor": ["Solo en celular"], "respaldo": "celular"}],
}


@pytest.mark.parametrize("campo_afectado", ["plataformas", "plataforma", "Plataformas", "producto.plataformas", None, "contexto"])
@pytest.mark.parametrize("forma", list(CAMBIOS_DE_LA_IA))
def test_caso_de_nico_no_se_vuelve_a_preguntar_donde_se_usa(orquestador, proyecto, falso, campo_afectado, forma):
    p4 = _preparar(proyecto, campo_afectado)
    falso.agregar({"mensaje": MENSAJE_QWEN, "cambios": CAMBIOS_DE_LA_IA[forma], "preguntas_resueltas": [p4.id]})
    if campo_afectado in (None, "contexto"):
        # T129: la pregunta no nombraba las plataformas. Ya no se adivina por palabras clave: lo entiende la IA en
        # la consulta de cobertura, que ve las respuestas dadas y dice cuál ya contesta la falta.
        falso.agregar_cobertura({"ya_respondida_en": p4.id})
    resultado = orquestador.responder(p4.id, "Desde el celular")
    assert p4.estado == EstadoPregunta.RESPONDIDA
    assert all(q.campo_afectado != "plataformas" for q in resultado.preguntas_nuevas)
    assert all(q.texto != "¿Dónde se va a usar el producto?" for q in resultado.preguntas_nuevas)
    # La IA no mandó preguntas: el mensaje ya no las anuncia.
    assert "Agregué preguntas" not in resultado.mensaje
    # T132: «Registré…» queda solo si algo se guardó de verdad en este turno.
    if resultado.campos_cambiados:
        assert resultado.mensaje.startswith("Registré que la app se usará solo en celular.")
    else:
        assert "Registré" not in resultado.mensaje


@pytest.mark.parametrize("campo_afectado", ["plataformas", "plataforma", "producto.plataformas", None])
@pytest.mark.parametrize("forma", list(CAMBIOS_DE_LA_IA))
def test_el_campo_queda_registrado(orquestador, proyecto, falso, campo_afectado, forma):
    p4 = _preparar(proyecto, campo_afectado)
    falso.agregar({"mensaje": "Registré.", "cambios": CAMBIOS_DE_LA_IA[forma]})
    resultado = orquestador.responder(p4.id, "Desde el celular")
    plataformas = proyecto.etapas[Etapa.PRODUCTO].artefacto.get("plataformas")
    if forma == "cita_parafraseada":
        assert plataformas == ["Móvil"]  # el cambio de la IA ya no se descarta
    elif campo_afectado is None:
        assert not plataformas  # sin campo nombrado no se adivina dónde guardarlo (pero tampoco se repregunta)
    else:
        assert plataformas == ["Desde el celular"]  # la respuesta del usuario, tal cual
        assert "plataformas" in resultado.campos_cambiados
        assert any(e.accion == "respuesta_registrada" for e in proyecto.auditoria)


# ---------------------------------------------------------------------------
# Genérico: cualquier campo de texto, cualquier rubro
# ---------------------------------------------------------------------------

RUBROS = {
    "peluqueria": {
        "plataformas": "En el navegador web",
        "mvp_incluye": "Reservar una hora y cancelarla",
        "mvp_excluye": "Pagos dentro de la app",
        "nombre_producto": "Agenda Corte",
    },
    "biblioteca": {
        "plataformas": "En el computador del colegio",
        "mvp_incluye": "Pedir un libro y devolverlo",
        "mvp_excluye": "Recomendaciones de lectura",
        "nombre_producto": "PrestaLibro",
    },
    "gastos": {
        "plataformas": "En varios",
        "mvp_incluye": "Anotar un gasto y ver cuánto debe cada uno",
        "mvp_excluye": "Conexión con el banco",
        "nombre_producto": "Cuentas Claras",
    },
}


@pytest.mark.parametrize("rubro", list(RUBROS))
@pytest.mark.parametrize("campo", ["plataformas", "mvp_incluye", "mvp_excluye", "nombre_producto"])
def test_cualquier_pregunta_de_cobertura_respondida_queda_guardada_aunque_la_ia_no_la_guarde(rubro, campo):
    proyecto = Proyecto.nuevo(rubro, "idea")
    falso = ProveedorFalso()
    orquestador = Orquestador(proyecto, falso, max_reintentos=2)
    proyecto.guardar_artefacto(Etapa.PRODUCTO, dict(BASE), "prueba")
    falta = next(f for f in cobertura.faltas_producto(proyecto) if f.campo == campo)
    pregunta = cobertura.agregar_pregunta(proyecto, falta)  # la de respaldo (T129)
    falso.agregar({"mensaje": "Anotado."})  # la IA no registra nada
    resultado = orquestador.responder(pregunta.id, RUBROS[rubro][campo])
    valor = proyecto.etapas[Etapa.PRODUCTO].artefacto.get(campo)
    assert valor == (RUBROS[rubro][campo] if campo in cobertura.CAMPOS_TEXTO else [RUBROS[rubro][campo]])
    assert all(q.campo_afectado != campo for q in resultado.preguntas_nuevas)


def test_no_pisa_lo_que_registro_la_ia(orquestador, proyecto, falso):
    p4 = _preparar(proyecto, "plataformas")
    falso.agregar({"mensaje": "Registré.", "cambios": [{"campo": "plataformas", "valor": ["Android"], "respaldo": "celular"}]})
    orquestador.responder(p4.id, "Desde el celular")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["plataformas"] == ["Android"]
    assert not any(e.accion == "respuesta_registrada" for e in proyecto.auditoria)


@pytest.mark.parametrize("respuesta", ["Sí", "No, todavía no", "No sé", "Aún no lo sé", "Da igual", "Lo veo más adelante"])
def test_una_respuesta_que_no_decide_nada_no_se_guarda_como_valor(orquestador, proyecto, falso, respuesta):
    p4 = _preparar(proyecto, "mvp_excluye", "¿Habrá pagos dentro de la app?")
    falso.agregar({"mensaje": "Anotado."})
    orquestador.responder(p4.id, respuesta)
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("mvp_excluye")


def test_campos_con_partes_los_arma_la_ia_y_no_el_programa(orquestador, proyecto, falso):
    proyecto.guardar_artefacto(Etapa.PRODUCTO, {"problema": "x"}, "prueba")
    pregunta = proyecto.agregar_pregunta(
        etapa=Etapa.PRODUCTO, texto="¿Quiénes van a usar el producto?", bloqueante=False, campo_afectado="usuarios"
    )
    falso.agregar({"mensaje": "Anotado."})
    resultado = orquestador.responder(pregunta.id, "Socios y la persona que administra")
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("usuarios")
    # pero tampoco se vuelve a preguntar en el mismo turno
    assert all(q.campo_afectado != "usuarios" for q in resultado.preguntas_nuevas)


@pytest.mark.parametrize("nombre, esperado", [
    ("plataformas", "plataformas"), ("plataforma", "plataformas"), ("Plataformas", "plataformas"),
    ("producto.plataformas", "plataformas"), ("usuario", "usuarios"), ("requisito_funcional", "requisitos_funcionales"),
    ("requisitos_funcionales[0].descripcion", "requisitos_funcionales"), ("casos borde", "casos_borde"),
    ("Nombre del producto", "nombre_producto"), ("nombre", "nombre_producto"), ("resultados", "resultados_esperados"),
    ("mvp", None), ("algo_inventado", None), ("", None), (None, None),
])
def test_campo_de_producto_tolera_como_lo_escribe_la_ia(nombre, esperado):
    assert cobertura.campo_de_producto(nombre) == esperado


# ---------------------------------------------------------------------------
# Respaldo de citas cortas (T65 + T127)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cita, respaldada", [
    ("solo celular", True),          # el caso de Nico
    ("celular", True),
    ("el celular", True),
    ("no celular", False),           # agrega una negación que el usuario no escribió
    ("solo tablet", False),          # palabra que el usuario no escribió
    ("web", False),
])
def test_cita_corta(cita, respaldada):
    textos = [normalizar("Desde el celular")]
    assert esta_respaldado(cita, textos) is respaldada


def test_cita_corta_con_negacion_que_si_escribio():
    assert esta_respaldado("sin cuenta", [normalizar("Lo usan personas sin cuenta")])


# ---------------------------------------------------------------------------
# El mensaje no anuncia preguntas que no llegaron
# ---------------------------------------------------------------------------


def test_se_quita_el_anuncio_si_no_hay_preguntas():
    limpio, quitadas = quitar_preguntas_no_hechas(MENSAJE_QWEN, 0)
    assert limpio == "Registré que la app se usará solo en celular."
    assert len(quitadas) == 1


def test_con_preguntas_el_mensaje_no_se_toca():
    assert quitar_preguntas_no_hechas(MENSAJE_QWEN, 2) == (MENSAJE_QWEN, [])


@pytest.mark.parametrize("oracion", ["Te dejo una pregunta sobre el alcance.", "Añadí dos preguntas.", "Hice una pregunta más."])
def test_frases_que_anuncian_preguntas(oracion):
    assert quitar_preguntas_no_hechas(oracion, 0)[1]


@pytest.mark.parametrize("oracion", ["Registré tu respuesta a la pregunta.", "Respondiste todas las preguntas."])
def test_frases_que_no_anuncian_preguntas(oracion):
    assert quitar_preguntas_no_hechas(oracion, 0) == (oracion, [])


# ---------------------------------------------------------------------------
# Sin loops: con una IA que nunca registra nada, cada pregunta sale una sola vez y la conversación termina
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rubro", list(RUBROS))
def test_sin_loops_ni_repeticiones_con_una_ia_que_no_registra(rubro):
    proyecto = Proyecto.nuevo(rubro, "idea")
    falso = ProveedorFalso()
    orquestador = Orquestador(proyecto, falso, max_reintentos=2)
    falso.agregar({"mensaje": "Hola."})
    orquestador.turno("Hola")
    vistos = []
    for _ in range(40):
        en_pantalla = orquestador.en_pantalla()
        if en_pantalla is None:
            break
        vistos.append(en_pantalla.texto)
        falso.agregar({"mensaje": "Anotado. Agregué preguntas."})
        orquestador.responder(en_pantalla.id, RUBROS[rubro].get(en_pantalla.campo_afectado, "Algo concreto del usuario"))
    else:
        pytest.fail("la conversación no terminó")
    assert len(vistos) == len(set(vistos)), vistos
    for campo in ("plataformas", "mvp_incluye", "mvp_excluye", "nombre_producto"):
        assert proyecto.etapas[Etapa.PRODUCTO].artefacto.get(campo), campo


def test_sin_campo_nombrado_la_ia_dice_que_ya_esta_respondido_y_se_guarda(orquestador, proyecto, falso):
    """T129 (antes T128 lo adivinaba por las palabras de la pregunta y sus opciones)."""
    pregunta = _preparar(proyecto, None, "¿Desde dónde se inscribirán las personas?")
    pregunta.opciones = ["Celular", "Computador"]
    falso.agregar({"mensaje": "Perfecto."})
    falso.agregar_cobertura({"ya_respondida_en": pregunta.id})
    resultado = orquestador.responder(pregunta.id, "Celular")
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["plataformas"] == ["Celular"]
    assert "plataformas" in resultado.campos_cambiados
    assert all(q.campo_afectado != "plataformas" for q in resultado.preguntas_nuevas)
    assert any(e.accion == "cobertura_ya_respondida" for e in proyecto.auditoria)


def test_sin_campo_nombrado_no_se_adivina_por_palabras_clave(orquestador, proyecto, falso):
    """T129: sin la IA (o si no lo reconoce), el programa no guarda «Celular» en plataformas por sí solo."""
    pregunta = _preparar(proyecto, None, "¿Desde dónde se inscribirán las personas?")
    pregunta.opciones = ["Celular", "Computador"]
    falso.agregar({"mensaje": "Perfecto."})
    orquestador.responder(pregunta.id, "Celular")
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("plataformas")


def test_la_ia_no_puede_dar_por_respondida_una_falta_con_una_pregunta_que_no_existe(orquestador, proyecto, falso):
    pregunta = _preparar(proyecto, None, "¿Desde dónde se inscribirán las personas?")
    falso.agregar({"mensaje": "Perfecto."})
    falso.agregar_cobertura({"ya_respondida_en": "P-099"})
    resultado = orquestador.responder(pregunta.id, "Celular")
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("plataformas")
    assert [q.campo_afectado for q in resultado.preguntas_nuevas] == ["plataformas"]


def test_sin_campo_nombrado_y_texto_libre_no_se_adivina_donde_guardarlo(orquestador, proyecto, falso):
    pregunta = _preparar(proyecto, None, "¿Cuál es el nombre de la persona que administra?")
    falso.agregar({"mensaje": "Anotado."})
    orquestador.responder(pregunta.id, "Marta")
    assert not proyecto.etapas[Etapa.PRODUCTO].artefacto.get("nombre_producto")


def test_si_respondio_no_se_no_se_le_insiste_con_la_misma_pregunta(orquestador, proyecto, falso):
    pregunta = _preparar(proyecto, "mvp_excluye", "¿Qué dejarían para más adelante?")
    falso.agregar({"mensaje": "Sin problema."})
    orquestador.responder(pregunta.id, "No sé todavía")
    assert cobertura._ya_preguntado(proyecto, "mvp_excluye", segunda_vuelta=False)
    assert cobertura._ya_preguntado(proyecto, "mvp_excluye", segunda_vuelta=True)
