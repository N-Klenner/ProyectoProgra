"""T113: incongruencias de la prueba de Nico (21-11, Qwen 3.5 9B, Producto).

1. La IA escribió «La etapa Producto ahora está completa con todos los campos requeridos» mientras el
   programa mostraba «Falta al menos un requisito funcional».
2. Esa falta no tuvo pregunta: la IA ya había preguntado por el campo, la respuesta quedó en otro campo y la
   cobertura (T107) lo daba por preguntado.
3. El recorrido principal se veía «1. 1. …» porque los pasos traían su número.
"""

import pytest

from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.numeracion import sin_numeracion
from ideator.orquestador import cobertura
from ideator.orquestador.completitud import MENSAJE_SI_NO_QUEDA_NADA, afirma_completa, quitar_falsa_completitud
from ideator.orquestador.compuertas import pendientes

# Tal cual la captura de Nico.
MENSAJE_QWEN = (
    "He registrado el nombre provisional del producto como 'Comparador de Farmacias RM'. La etapa Producto "
    "ahora está completa con todos los campos requeridos."
)

# Producto como quedó en la prueba: todo definido salvo los requisitos funcionales.
PRODUCTO_SIN_REQUISITOS = {
    "nombre_producto": "Comparador",
    "resumen": "Compara ofertas cercanas.",
    "problema": "Hay que revisar varios sitios para comparar.",
    "contexto": "En una ciudad.",
    "usuarios": [{"id": "U-01", "nombre": "Comprador", "descripcion": "Persona que compra."}],
    "resultados_esperados": [{"criterio": "Encuentra la mejor oferta", "meta": "En menos de 2 minutos"}],
    "plataformas": ["Android"],
    "mvp_incluye": ["Buscar y comparar"],
    "mvp_excluye": ["Versión web"],
    "recorrido_principal": ["Busca", "Ve la lista", "Cambia el orden"],
    "casos_borde": [{"situacion": "Una fuente no responde", "comportamiento": "Usa la otra", "donde": "Lista"}],
}


def _producto(proyecto, datos):
    proyecto.guardar_artefacto(Etapa.PRODUCTO, dict(datos), "prueba")


# ---------------------------------------------------------------------------
# 1. «La etapa está completa» cuando falta algo
# ---------------------------------------------------------------------------


def test_caso_de_nico_se_quita_la_afirmacion_y_queda_lo_registrado(orquestador, proyecto, falso):
    _producto(proyecto, PRODUCTO_SIN_REQUISITOS)
    assert pendientes(proyecto, Etapa.PRODUCTO) == ["Falta al menos un requisito funcional."]
    falso.agregar({"mensaje": MENSAJE_QWEN})
    resultado = orquestador.turno("Ponle «Comparador» por ahora.")
    esperado = "He registrado el nombre provisional del producto como 'Comparador de Farmacias RM'."
    assert resultado.mensaje == esperado
    assert proyecto.mensajes[-1].contenido == esperado
    assert any(e.accion == "afirmacion_quitada" for e in proyecto.auditoria)


def test_si_no_falta_nada_el_mensaje_no_se_toca():
    assert quitar_falsa_completitud(MENSAJE_QWEN, []) == (MENSAJE_QWEN, [])


@pytest.mark.parametrize("oracion", [
    "La etapa Producto ahora está completa con todos los campos requeridos.",
    "Con esto, la especificación queda lista.",
    "Todo quedó completo.",
    "La etapa está lista para aprobar.",
    "Ya puedes aprobar la etapa.",
    "Ya no falta nada.",
    "Todos los puntos están definidos.",
    "El diseño de datos ha quedado terminado.",
])
def test_frases_que_dan_la_etapa_por_completa(oracion):
    assert afirma_completa(oracion)


@pytest.mark.parametrize("oracion", [
    "He registrado los requisitos que me diste.",
    "Registré todos los datos que me diste.",
    "La lista muestra las farmacias completas con su precio.",
    "Queda pendiente definir los requisitos.",
    "El usuario completa la compra en la tienda.",
])
def test_frases_normales_no_se_quitan(oracion):
    assert not afirma_completa(oracion)


def test_si_todo_el_mensaje_era_la_afirmacion_queda_un_mensaje_corto():
    assert quitar_falsa_completitud("La etapa está completa.", ["Falta algo."])[0] == MENSAJE_SI_NO_QUEDA_NADA


# ---------------------------------------------------------------------------
# 2. Toda falta del checklist tiene su pregunta
# ---------------------------------------------------------------------------


def test_caso_de_nico_la_ia_pregunto_por_el_campo_pero_sigue_vacio(orquestador, proyecto, falso):
    _producto(proyecto, PRODUCTO_SIN_REQUISITOS)
    # La IA preguntó por los requisitos; la respuesta terminó registrada en el recorrido.
    hecha = proyecto.agregar_pregunta(
        etapa=Etapa.PRODUCTO, texto="¿Qué debe mostrar cada resultado?", campo_afectado="requisitos_funcionales"
    )
    hecha.estado, hecha.respuesta = EstadoPregunta.RESPONDIDA, "Precio, distancia y hora."
    falso.agregar({"mensaje": "Registré el nombre."})
    resultado = orquestador.turno("Ponle «Comparador».")
    [pregunta] = resultado.preguntas_nuevas
    assert pregunta.campo_afectado == "requisitos_funcionales"
    assert cobertura.es_de_respaldo(pregunta)


def test_la_pregunta_del_programa_no_se_repite(orquestador, proyecto, falso):
    _producto(proyecto, PRODUCTO_SIN_REQUISITOS)
    texto = next(p.texto for p in cobertura.PREGUNTAS_PRODUCTO if p.campo == "requisitos_funcionales")
    hecha = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=texto, campo_afectado="requisitos_funcionales")
    hecha.estado, hecha.respuesta = EstadoPregunta.RESPONDIDA, "No sé"
    assert cobertura.siguiente_pregunta(proyecto) is None


def test_primero_los_campos_que_nadie_pregunto(proyecto):
    # Problema preguntado por la IA y sin registrar; usuarios nunca preguntado: va primero usuarios.
    hecha = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Qué te molesta hoy?", campo_afectado="problema")
    hecha.estado, hecha.respuesta = EstadoPregunta.RESPONDIDA, "No sé"
    assert cobertura.siguiente_pregunta(proyecto).campo == "usuarios"


def test_cada_falta_posible_del_checklist_tiene_su_pregunta(proyecto):
    # Aunque la IA haya preguntado (y no registrado) TODOS los campos, cada falta recibe una pregunta.
    for p in cobertura.PREGUNTAS_PRODUCTO:
        q = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=f"Pregunta de la IA sobre {p.campo}", campo_afectado=p.campo)
        q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "algo"
    preguntados = set()
    while (siguiente := cobertura.siguiente_pregunta(proyecto)) is not None:
        preguntados.add(siguiente.campo)
        q = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=siguiente.texto, campo_afectado=siguiente.campo)
        q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "algo"
    assert preguntados == {p.campo for p in cobertura.PREGUNTAS_PRODUCTO}


# ---------------------------------------------------------------------------
# 3. Pasos sin numeración doble
# ---------------------------------------------------------------------------


def test_recorrido_de_nico_se_guarda_sin_numeros(orquestador, proyecto, falso):
    pasos = [
        "1. El usuario busca un medicamento.",
        "2. La app muestra una lista de farmacias con stock.",
        "3. Cada resultado incluye: precio, distancia y hora de última actualización.",
    ]
    falso.agregar({"mensaje": "ok", "cambios": [{"campo": "recorrido_principal", "respaldo": "busca un medicamento", "valor": pasos}]})
    orquestador.turno("El usuario busca un medicamento y ve la lista.")
    guardado = proyecto.etapas[Etapa.PRODUCTO].artefacto.get("recorrido_principal")
    assert guardado and guardado[0] == "El usuario busca un medicamento."


@pytest.mark.parametrize("valores, esperado", [
    (["1. Uno", "2. Dos"], ["Uno", "Dos"]),
    (["1) Uno", "2) Dos"], ["Uno", "Dos"]),
    (["Paso 1: Uno", "Paso 2: Dos"], ["Uno", "Dos"]),
    (["1 - Uno", "2 - Dos"], ["Uno", "Dos"]),
    (["2 horas como máximo"], ["2 horas como máximo"]),
    (["1. Uno", "3. Tres"], ["1. Uno", "3. Tres"]),
    (["Uno", "2. Dos"], ["Uno", "2. Dos"]),
    ([{"id": 1}], [{"id": 1}]),
])
def test_sin_numeracion(valores, esperado):
    assert sin_numeracion(valores) == esperado


def test_el_documento_no_duplica_los_numeros(proyecto_completo):
    from ideator.exportar import renderizar  # noqa: PLC0415

    artefacto = dict(proyecto_completo.etapas[Etapa.PRODUCTO].artefacto)
    artefacto["recorrido_principal"] = ["1. Busca.", "2. Elige."]
    proyecto_completo.etapas[Etapa.PRODUCTO].artefacto = artefacto
    texto = "\n".join(renderizar(proyecto_completo).values())
    assert "1. Busca." in texto and "1. 1." not in texto
