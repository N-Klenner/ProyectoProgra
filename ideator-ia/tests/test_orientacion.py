"""T68: las orientaciones de Producto no inventan marcas ni servicios que el usuario no nombró."""

from ideator.esquemas.comunes import Etapa
from ideator.orquestador.orientacion import limpiar_orientacion, nombres_desconocidos
from ideator.orquestador.respaldo import normalizar

USUARIO = [normalizar("Quiero comparar precios de remedios en Salcobrand y Cruz Verde de Santiago")]
GROUPON = (
    "En proyectos de comparación de precios, lo habitual es integrar con APIs de terceros (como Groupon o "
    "agregadores locales) para no tener que gestionar contratos individuales con cada farmacia desde el día uno."
)


def test_el_caso_real_quita_el_ejemplo_entre_parentesis():
    texto, quitados = limpiar_orientacion(GROUPON, USUARIO)
    assert texto == (
        "En proyectos de comparación de precios, lo habitual es integrar con APIs de terceros para no tener "
        "que gestionar contratos individuales con cada farmacia desde el día uno."
    )
    assert quitados == ["Groupon"]


def test_una_marca_fuera_de_parentesis_descarta_la_orientacion():
    texto, quitados = limpiar_orientacion("Lo habitual es usar Rappi para el despacho.", USUARIO)
    assert texto is None and quitados == ["Rappi"]


def test_se_aceptan_siglas_plataformas_inicios_de_oracion_y_lo_que_nombro_el_usuario():
    texto = (
        "Lo habitual es partir por Android. Muchas apps de Santiago muestran Salcobrand y Cruz Verde por "
        "separado; una API propia (o un MVP sin cuenta) simplifica. En iOS se publica después."
    )
    assert nombres_desconocidos(texto, USUARIO) == []
    assert limpiar_orientacion(texto, USUARIO) == (texto, [])


def test_orientacion_vacia_queda_vacia():
    assert limpiar_orientacion("  ", USUARIO) == (None, [])
    assert limpiar_orientacion(None, USUARIO) == (None, [])


def test_en_producto_la_pregunta_se_guarda_con_la_orientacion_limpia(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [
        {"texto": "¿De dónde salen los precios?", "bloqueante": False, "sugerencia": GROUPON},
        {"texto": "¿Cómo se despacha?", "bloqueante": False, "sugerencia": "Lo habitual es usar Rappi."},
    ]})
    resultado = orquestador.turno("Quiero comparar ofertas")
    primera, segunda = resultado.preguntas_nuevas
    assert "Groupon" not in primera.sugerencia and primera.sugerencia.startswith("En proyectos")
    assert segunda.sugerencia is None
    # T137 (error 13): «orientacion_pedida» es la consulta corta que pide la orientación de la que quedó sin ella.
    acciones = [(e.accion, e.detalle) for e in proyecto.auditoria if e.accion.startswith("orientacion_") and e.accion != "orientacion_pedida"]
    assert acciones == [
        ("orientacion_recortada", "P-001: nombraba Groupon, que el usuario no mencionó"),
        ("orientacion_descartada", "P-002: nombraba Rappi, que el usuario no mencionó"),
    ]


def test_en_etapas_tecnicas_la_orientacion_puede_nombrar_tecnologias(orquestador, proyecto, falso):
    from conftest import completar_hasta

    completar_hasta(proyecto, Etapa.PRODUCTO)  # queda en Datos
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [
        {"texto": "¿Guardamos el historial de precios?", "bloqueante": False,
         "sugerencia": "Lo habitual es PostgreSQL con una tabla de historial."},
    ]})
    resultado = orquestador.turno("Sigamos")
    assert resultado.preguntas_nuevas[0].sugerencia == "Lo habitual es PostgreSQL con una tabla de historial."
