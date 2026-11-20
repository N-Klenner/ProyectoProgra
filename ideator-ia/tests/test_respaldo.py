"""T65: en Producto solo se registra lo que el usuario dijo; lo que la IA inventa se descarta.

Reproduce la prueba real con LM Studio (Qwen 9B): con una idea de tres frases, el primer turno llenó 15
campos de Producto (usuarios, plataforma «web», MVP, reglas de negocio, riesgos...) que nadie había dicho.
"""

from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import RespuestaTurno
from ideator.orquestador import Orquestador
from ideator.orquestador.respaldo import esta_respaldado, normalizar, textos_del_usuario, texto_propio
from ideator.proveedores.base import esquema_para_llm

IDEA = (
    "Quiero hacer una app para comparar precios de remedios en farmacias de Santiago. Siempre tengo que "
    "andar revisando varias páginas para ver dónde está más barato, y a veces llego al local y no hay "
    "stock. La idea es ver de una vez dónde conviene ir a comprar"
)

# Lo que devolvió el modelo en la prueba real (resumido): 15 campos, casi todos sin base en la idea.
PRIMER_TURNO_REAL = {
    "mensaje": "Entendido: el equipo quiere comparar precios de medicamentos en farmacias de Santiago.",
    "cambios": [
        {"campo": "problema", "respaldo": "Siempre tengo que andar revisando varias páginas para ver dónde está más barato",
         "valor": "El usuario necesita ahorrar tiempo y dinero revisando múltiples páginas de farmacias."},
        {"campo": "contexto", "respaldo": "farmacias de Santiago", "valor": "Alcance limitado a Santiago (Chile)."},
        {"campo": "usuarios", "respaldo": "Quiero hacer una app",
         "valor": [{"id": "U-01", "nombre": "Comprador de medicamentos", "descripcion": "Persona que compara precios"}]},
        {"campo": "plataformas", "respaldo": "una aplicación web", "valor": ["web"]},
        {"campo": "mvp_incluye", "valor": ["Búsqueda por nombre", "Orden por precio"]},
        {"campo": "reglas_negocio", "respaldo": "solo stock disponible o en camino",
         "valor": [{"id": "RN-01", "descripcion": "Solo se muestran resultados 'disponible' o 'en camino'."}]},
        {"campo": "riesgos", "respaldo": "", "valor": ["Las farmacias bloquean el scraping"]},
    ],
    "preguntas_nuevas": [{"texto": "¿Quiénes usarán la app y necesitan una cuenta?", "bloqueante": False}],
}


def _proyecto_farmacias() -> Proyecto:
    return Proyecto.nuevo("Caso prueba farmacias 01", IDEA)


def test_primer_turno_real_solo_registra_lo_que_dice_la_idea(falso):
    proyecto = _proyecto_farmacias()
    falso.agregar(PRIMER_TURNO_REAL)
    resultado = Orquestador(proyecto, falso).iniciar()

    assert resultado.campos_cambiados == ["problema", "contexto"]
    producto = proyecto.artefacto(Etapa.PRODUCTO)
    assert producto.usuarios == [] and producto.plataformas == [] and producto.reglas_negocio == []
    assert producto.mvp_incluye == [] and producto.riesgos == []
    # Nada se reintentó: descartar no cuesta otra llamada al modelo
    assert resultado.reintentos == 0 and len(falso.llamadas) == 1
    descartados = {d.split(":")[0] for d in resultado.campos_descartados}
    assert descartados == {"usuarios", "plataformas", "mvp_incluye", "reglas_negocio", "riesgos"}
    # Queda en la auditoría por qué no se registró cada uno
    eventos = [e for e in proyecto.auditoria if e.accion == "cambio_descartado"]
    assert len(eventos) == 5 and all(e.etapa == Etapa.PRODUCTO for e in eventos)


def test_en_el_primer_turno_ni_una_cita_real_permite_llenar_usuarios(falso):
    proyecto = _proyecto_farmacias()
    falso.agregar({
        "mensaje": "Hola.",
        "cambios": [{"campo": "usuarios", "respaldo": "comparar precios de remedios",
                     "valor": [{"id": "U-01", "nombre": "Comprador", "descripcion": "x"}]}],
        "preguntas_nuevas": [{"texto": "¿Quiénes usarán la app?", "bloqueante": False}],
    })
    resultado = Orquestador(proyecto, falso).iniciar()
    assert resultado.campos_cambiados == []
    assert resultado.campos_descartados == ["usuarios: la idea inicial no alcanza para definirlo: se pregunta"]


def test_la_instruccion_de_inicio_no_cuenta_como_palabras_del_usuario(falso):
    # INSTRUCCION_INICIAR dice "primer turno" y "problema": citarla no respalda nada
    proyecto = _proyecto_farmacias()
    falso.agregar({
        "mensaje": "Hola.",
        "cambios": [{"campo": "problema", "respaldo": "Este es el primer turno", "valor": "Inventado"}],
        "preguntas_nuevas": [{"texto": "¿Quiénes usarán la app?", "bloqueante": False}],
    })
    resultado = Orquestador(proyecto, falso).iniciar()
    assert resultado.campos_cambiados == []
    assert resultado.campos_descartados == ["problema: cita algo que el usuario no escribió"]


def test_turno_normal_registra_lo_respaldado_y_descarta_lo_inventado(orquestador, proyecto, falso):
    falso.agregar({
        "mensaje": "Registré la plataforma.",
        "cambios": [
            {"campo": "plataformas", "respaldo": "solo Android", "valor": ["Android"]},
            {"campo": "seguridad", "respaldo": "cifrado de extremo a extremo", "valor": ["Cifrado E2E"]},
        ],
    })
    resultado = orquestador.turno("La app es solo Android, por ahora.")
    assert resultado.campos_cambiados == ["plataformas"]
    assert resultado.campos_descartados == ["seguridad: cita algo que el usuario no escribió"]
    assert proyecto.artefacto(Etapa.PRODUCTO).seguridad == []


def test_lo_que_el_usuario_dijo_antes_tambien_respalda(orquestador, proyecto, falso):
    falso.agregar(
        {"mensaje": "Anotado."},
        {"mensaje": "Registré los usuarios.", "cambios": [
            {"campo": "usuarios", "respaldo": "la usan personas sin cuenta",
             "valor": [{"id": "U-01", "nombre": "Persona", "descripcion": "Sin cuenta"}]},
        ]},
    )
    orquestador.turno("La usan personas sin cuenta.")
    resultado = orquestador.turno("Sigamos.")
    assert resultado.campos_cambiados == ["usuarios"]


def test_la_respuesta_a_una_pregunta_respalda_pero_el_texto_de_la_pregunta_no(orquestador, proyecto, falso):
    falso.agregar(
        {"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Habrá pagos con tarjeta en la app?", "bloqueante": False}]},
        {"mensaje": "Registré.", "cambios": [
            {"campo": "mvp_excluye", "respaldo": "pagos con tarjeta en la app", "valor": ["Pagos"]},
        ]},
    )
    orquestador.turno("Hola")
    resultado = orquestador.responder("P-001", "Prefiero verlo más adelante")
    assert resultado.campos_cambiados == []
    assert resultado.campos_descartados == ["mvp_excluye: cita algo que el usuario no escribió"]


def test_una_confirmacion_corta_respalda_lo_propuesto(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "Registré el MVP.", "cambios": [
        {"campo": "mvp_incluye", "respaldo": "sí, de acuerdo", "valor": ["Búsqueda", "Comparación"]},
    ]})
    resultado = orquestador.turno("Sí, de acuerdo con ese MVP.")
    assert resultado.campos_cambiados == ["mvp_incluye"]


def test_las_etapas_tecnicas_no_exigen_respaldo(orquestador, proyecto, falso):
    from conftest import completar_hasta

    completar_hasta(proyecto, Etapa.PRODUCTO)  # queda en Datos
    falso.agregar({"mensaje": "ok", "cambios": [{"campo": "motor", "valor": "MySQL 8"}]})
    resultado = orquestador.turno("Usa lo habitual")
    assert resultado.campos_cambiados == ["motor"] and resultado.campos_descartados == []


def test_en_la_revision_se_exige_respaldo_solo_para_producto(orquestador, proyecto, falso):
    from conftest import completar_hasta

    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    falso.agregar({"mensaje": "ok", "cambios": [
        {"etapa": "producto", "campo": "riesgos", "valor": ["Inventado"]},
        {"etapa": "frontend", "campo": "formatos", "valor": ["Precio: $1.990 CLP"]},
    ]})
    resultado = orquestador.turno("Los precios con punto de miles")
    assert resultado.campos_cambiados == ["frontend.formatos"]
    assert resultado.campos_descartados == ["producto.riesgos: sin respaldo"]


def test_cita_tolera_tildes_mayusculas_y_parafrasis_cercana():
    textos = [normalizar("Siempre tengo que andar revisando varias páginas para ver dónde está más barato")]
    assert esta_respaldado("REVISANDO VARIAS PAGINAS", textos)
    assert esta_respaldado("tengo que revisar varias páginas para ver dónde está más barato", textos)
    assert not esta_respaldado("comparar precios de bencina", textos)
    assert not esta_respaldado("barat", textos)  # trozos de palabra no cuentan
    assert not esta_respaldado("", textos)


def test_texto_propio_quita_la_pregunta_y_el_prefijo_de_la_idea():
    assert texto_propio("Respuesta a P-003 («¿Web o móvil?»): Móvil") == "Móvil"
    assert texto_propio("Idea inicial: comparar precios") == "comparar precios"
    corregida = "Respuesta a P-001 («¿Web o móvil?»): Móvil\n\n(Corrijo mi respuesta anterior, que era «Web». Actualiza lo que dependía de ella.)"
    assert texto_propio(corregida) == "Móvil"


def test_textos_del_usuario_no_incluyen_cierres_automaticos(proyecto):
    from ideator.esquemas.comunes import EstadoPregunta

    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="x")
    pregunta.estado, pregunta.respuesta = EstadoPregunta.RESPONDIDA, "Se cerró sola: el dato ya está completo."
    assert not any("cerro sola" in t for t in textos_del_usuario(proyecto, None))


def test_el_esquema_para_la_ia_exige_respaldo_antes_del_valor():
    item = esquema_para_llm(RespuestaTurno)["properties"]["cambios"]["items"]
    assert item["required"][:3] == ["campo", "respaldo", "valor"]
    assert list(item["properties"])[:3] == ["campo", "respaldo", "valor"]
