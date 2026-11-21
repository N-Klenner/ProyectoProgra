"""T116: estado único de la Revisión final en el resumen, auditoría automática y descarga de los tres documentos."""

import io
import zipfile

from test_ideator import llevar_hasta, url

VACIO = {
    "etapa": "producto", "descripcion": "Falta decidir qué ve la persona cuando no hay resultados.",
    "pregunta": "¿Qué ve la persona cuando no hay resultados?", "opciones": ["Un aviso", "La lista vacía"],
}


def test_el_resumen_lleva_el_estado_de_la_revision(ana, proyecto, ia):
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["revision"]["estado"] == "bloqueada" and resumen["necesita_auditoria"] is False

    llevar_hasta(ana, proyecto, "arquitectura")
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["necesita_auditoria"] is True
    assert resumen["revision"] == {"estado": "sin_auditar", "puntos": [], "preguntas_sin_responder": []}

    # La interfaz la pide sola al entrar a la Revisión.
    ia.agregar({"mensaje": "Revisé todo.", "vacios": [VACIO]})
    r = ana.post(url(proyecto, "/preparacion"), json={"automatica": True})
    assert r.status_code == 200, r.text
    codigo = r.json()["preguntas_nuevas"][0]["codigo"]
    resumen = r.json()["resumen"]
    assert resumen["necesita_auditoria"] is False
    # Antes decía «Todo listo» (listo_para_generar) con esta pregunta abierta en el chat.
    assert resumen["listo_para_generar"] is True
    assert resumen["revision"]["estado"] == "preguntas"
    assert resumen["revision"]["preguntas_sin_responder"] == [codigo]

    # El resultado quedó en el chat de la Revisión.
    mensajes = ana.get(url(proyecto, "/etapas/revision/mensajes")).json()
    contenidos = [m["contenido"] for m in mensajes]
    assert "[Auditoría final automática al entrar a la Revisión]" in contenidos
    assert any(c.startswith("Revisé todo.") and "Me queda una pregunta" in c for c in contenidos)

    # Otra pestaña la pide de nuevo: 409 YA_INICIADO, sin llamar a la IA.
    r = ana.post(url(proyecto, "/preparacion"), json={"automatica": True})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "YA_INICIADO"

    # Generar igual: la pregunta pasa a supuesto y el estado queda «generados».
    r = ana.post(url(proyecto, "/exportaciones"))
    assert r.status_code == 201, r.text
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["revision"]["estado"] == "generados"

    # El .zip trae los tres documentos.
    exportacion = r.json()
    zip_ = ana.get(url(proyecto, f"/exportaciones/{exportacion['id']}/zip"))
    with zipfile.ZipFile(io.BytesIO(zip_.content)) as archivo:
        nombres = {n.rsplit("/", 1)[-1] for n in archivo.namelist()}
    assert nombres == {"especificacion-producto.md", "arquitectura.md", "pruebas.md"}


def test_una_bloqueante_es_un_punto_con_su_codigo(ana, proyecto, ia):
    llevar_hasta(ana, proyecto, "arquitectura")
    ia.agregar({"mensaje": "Algo vital.", "vacios": [{**VACIO, "bloqueante": True}]})
    r = ana.post(url(proyecto, "/preparacion"), json={"automatica": True}).json()
    codigo = r["preguntas_nuevas"][0]["codigo"]
    revision = r["resumen"]["revision"]
    assert revision["estado"] == "faltan"
    assert revision["puntos"] == [{
        "texto": f"Pregunta bloqueante abierta {codigo}: {VACIO['pregunta']}", "tipo": "bloqueante",
        "etapa": "revision", "pregunta": codigo,
    }]


def test_el_boton_sigue_funcionando_sin_cuerpo(ana, proyecto, ia):
    llevar_hasta(ana, proyecto, "arquitectura")
    ia.agregar({"mensaje": "Listo."})
    r = ana.post(url(proyecto, "/preparacion"))
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["revision"]["estado"] == "lista"
