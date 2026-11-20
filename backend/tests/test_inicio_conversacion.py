"""Al crear un proyecto, la IA inicia sola la conversación con la pregunta más importante (T53)."""

import uuid

from ideator.proveedores import ErrorProveedor
from sqlalchemy import update

from app.modelos import ahora
from app.modelos_ideator import EstadoIdeator

from conftest import agregar_miembro

PRIMER_TURNO = {
    "mensaje": "Hola. Entiendo que quieres comparar precios de farmacias.",
    "cambios": [{"campo": "problema", "respaldo": "Comparar precios de farmacias", "valor": "Comparar precios obliga a revisar varias farmacias."}],
    "preguntas_nuevas": [
        {"texto": "¿Quiénes usarán el comparador y necesitan cuenta?", "opciones": ["Público sin cuenta", "Con cuenta"],
         "bloqueante": True, "motivo": "Define datos, API y pantallas."},
        {"texto": "¿Cómo se llamará?", "bloqueante": False},
    ],
}


def url(proyecto, ruta=""):
    return f"/proyectos/{proyecto['id']}{ruta}"


def test_crear_proyecto_no_llama_a_la_ia(ana, proyecto, ia):
    assert ia.llamadas == []
    assert ana.get(url(proyecto, "/ideator")).json()["necesita_inicio"] is True


def test_iniciar_hace_la_primera_pregunta(ana, proyecto, ia):
    ia.agregar(PRIMER_TURNO)
    r = ana.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 200, r.text
    turno = r.json()
    # Hasta tres preguntas cortas en el primer turno (T69)
    assert [p["texto"] for p in turno["preguntas_nuevas"]] == ["¿Quiénes usarán el comparador y necesitan cuenta?", "¿Cómo se llamará?"]
    assert [p["bloqueante"] for p in turno["preguntas_nuevas"]] == [True, False]
    assert turno["campos_cambiados"] == ["problema"]
    assert turno["resumen"]["necesita_inicio"] is False
    assert turno["resumen"]["ocupado"] is None

    mensajes = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()
    assert [(m["rol"], m["contenido"]) for m in mensajes] == [
        ("usuario", "Idea inicial: Comparar precios de farmacias"),
        ("asistente", PRIMER_TURNO["mensaje"]),
    ]
    assert mensajes[0]["autor_nombre"] == "Ana"
    preguntas = ana.get(url(proyecto, "/preguntas")).json()
    assert [(p["codigo"], p["estado"]) for p in preguntas] == [("P-001", "abierta"), ("P-002", "abierta")]


def test_iniciar_dos_veces_es_ya_iniciado(ana, proyecto, ia):
    ia.agregar(PRIMER_TURNO)
    assert ana.post(url(proyecto, "/ideator/iniciar")).status_code == 200
    r = ana.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "YA_INICIADO"
    assert len(ia.llamadas) == 1


def test_escribir_a_mano_cuenta_como_inicio(ana, proyecto, ia):
    ia.agregar({"mensaje": "Entendido."})
    assert ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).status_code == 200
    assert ana.get(url(proyecto, "/ideator")).json()["necesita_inicio"] is False
    r = ana.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "YA_INICIADO"


def test_si_la_ia_falla_no_se_guarda_nada_y_se_puede_reintentar(ana, proyecto, ia, monkeypatch):
    original = ia.generar_json

    def caida(*args, **kwargs):
        raise ErrorProveedor("No se pudo conectar con LM Studio")

    monkeypatch.setattr(ia, "generar_json", caida)
    r = ana.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "IA_NO_DISPONIBLE"
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["necesita_inicio"] is True and resumen["ocupado"] is None
    assert ana.get(url(proyecto, "/etapas/producto/mensajes")).json() == []

    monkeypatch.setattr(ia, "generar_json", original)
    ia.agregar(PRIMER_TURNO)
    assert ana.post(url(proyecto, "/ideator/iniciar")).status_code == 200


def test_respeta_proyecto_ocupado_y_permisos(app, ana, beto, nuevo_cliente, proyecto, ia):
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    agregar_miembro(ana, beto, proyecto["id"], "editor")
    r = viewer.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"

    ana.get(url(proyecto, "/ideator"))  # crea el estado del proceso
    with app.state.fabrica_sesiones() as db:
        db.execute(update(EstadoIdeator).where(EstadoIdeator.proyecto_id == uuid.UUID(proyecto["id"])).values(
            ocupado_desde=ahora(), ocupado_por=uuid.UUID(ana.usuario["id"])))
        db.commit()
    r = beto.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PROYECTO_OCUPADO"
    assert ia.llamadas == []


def test_iniciar_no_registra_lo_que_la_idea_no_dice_y_lo_informa(ana, proyecto, ia):
    """T65/T66: el caso real con LM Studio llenó usuarios, plataforma y reglas a partir de tres frases."""
    ia.agregar({
        "mensaje": "Hola.",
        "cambios": [
            {"campo": "problema", "respaldo": "Comparar precios de farmacias", "valor": "Precios dispersos."},
            {"campo": "plataformas", "respaldo": "una aplicación web", "valor": ["web"]},
            {"campo": "reglas_negocio", "respaldo": "Comparar precios",
             "valor": [{"id": "RN-01", "descripcion": "Solo stock 'disponible' o 'en camino'."}]},
        ],
        "preguntas_nuevas": [{"texto": "¿Quiénes usarán el comparador?", "bloqueante": False}],
    })
    turno = ana.post(url(proyecto, "/ideator/iniciar")).json()
    assert turno["campos_cambiados"] == ["problema"]
    assert [d.split(":")[0] for d in turno["campos_descartados"]] == ["plataformas", "reglas_negocio"]
    artefacto = ana.get(url(proyecto, "/etapas/producto")).json()["artefacto"]
    assert artefacto["plataformas"] == [] and artefacto["reglas_negocio"] == []
