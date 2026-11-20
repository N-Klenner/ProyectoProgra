"""Revisión final, auditoría con IA y generación/descarga de los documentos."""

import io
import zipfile

from conftest import agregar_miembro
from test_ideator import llevar_hasta, url


def test_flujo_completo_hasta_descargar_los_documentos(ana, nuevo_cliente, proyecto, ia):
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    llevar_hasta(ana, proyecto, "arquitectura")
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["etapa_actual"] == "revision"
    assert resumen["preparacion_al_dia"] is False
    assert resumen["problemas_para_generar"] == [
        "Ejecuta /preparar: falta la auditoría final."
    ]

    r = ana.post(url(proyecto, "/exportaciones"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "NO_LISTO_PARA_GENERAR"

    ia.agregar({"mensaje": "Encontré un vacío.", "vacios": [{
        "etapa": "frontend", "descripcion": "No se define cuánto espera el GPS.",
        "pregunta": "¿Cuánto espera la app al GPS?", "opciones": ["5 s", "10 s"], "bloqueante": True,
    }]})
    r = ana.post(url(proyecto, "/preparacion"))
    assert r.status_code == 200, r.text
    preparacion = r.json()
    assert preparacion["preguntas_nuevas"][0]["etapa"] == "revision"
    assert preparacion["resumen"]["preparacion_al_dia"] is True
    assert any("GPS" in p for p in preparacion["resumen"]["problemas_para_generar"])

    codigo = preparacion["preguntas_nuevas"][0]["codigo"]
    ia.agregar({
        "mensaje": "Registré el tiempo de espera.",
        "cambios": [{"etapa": "frontend", "campo": "formatos", "valor": ["Precio: $1.990", "GPS: espera 10 s"]}],
        "preguntas_resueltas": [codigo],
    })
    assert ana.post(url(proyecto, f"/preguntas/{codigo}/responder"), json={"respuesta": "10 s"}).status_code == 200
    # T87: responder la pregunta de la auditoría no la invalida (antes obligaba a auditar otra vez).
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["preparacion_al_dia"] is True and resumen["listo_para_generar"] is True
    # Ejecutarla de nuevo solo revisa, sin IA: lo que haya en la cola del proveedor no se usa.
    ia.agregar({"mensaje": "Otro vacío.", "vacios": [{"etapa": "producto", "descripcion": "x", "pregunta": "¿Quién entra?", "bloqueante": True}]})
    otra = ana.post(url(proyecto, "/preparacion")).json()
    assert otra["preguntas_nuevas"] == [] and otra["resumen"]["listo_para_generar"] is True
    ia.respuestas.clear()

    r = viewer.post(url(proyecto, "/exportaciones"))
    assert r.status_code == 403
    r = ana.post(url(proyecto, "/exportaciones"))
    assert r.status_code == 201, r.text
    exportacion = r.json()
    assert exportacion["archivos"] == ["especificacion-producto.md", "arquitectura.md", "pruebas.md"]  # T96
    assert exportacion["generado_por"] == "Ana"

    # cualquier miembro descarga
    base = url(proyecto, f"/exportaciones/{exportacion['id']}")
    especificacion = viewer.get(f"{base}/archivos/especificacion-producto.md")
    assert especificacion.status_code == 200
    assert especificacion.headers["content-type"].startswith("text/markdown")
    assert "## 7. Requisitos funcionales" in especificacion.text
    assert "GPS: espera 10 s" in especificacion.text
    assert "App móvil con API y procesos programados" in viewer.get(f"{base}/archivos/arquitectura.md").text
    assert viewer.get(f"{base}/archivos/otro.md").status_code == 404

    paquete = viewer.get(f"{base}/zip")
    assert paquete.headers["content-type"] == "application/zip"
    assert sorted(zipfile.ZipFile(io.BytesIO(paquete.content)).namelist()) == ["arquitectura.md", "especificacion-producto.md", "pruebas.md"]

    assert [e["id"] for e in viewer.get(url(proyecto, "/exportaciones")).json()] == [exportacion["id"]]
    acciones = [r["accion"] for r in ana.get(url(proyecto, "/auditoria")).json()]
    assert acciones[0] == "documentos_generados"
    assert "preparacion_ejecutada" in acciones and "etapa_aprobada" in acciones


def test_forzar_no_omite_las_bloqueantes(ana, proyecto, ia):
    llevar_hasta(ana, proyecto, "arquitectura")
    ia.agregar({"mensaje": "ok", "vacios": [{"etapa": "api", "descripcion": "x", "pregunta": "¿Quién puede ver los precios?", "bloqueante": True}]})
    ana.post(url(proyecto, "/preparacion"))
    r = ana.post(url(proyecto, "/exportaciones"), json={"forzar": True})
    assert r.status_code == 409 and any("ver los precios" in p for p in r.json()["error"]["detalles"])


def test_lo_sin_responder_se_genera_como_supuesto(ana, proyecto, ia):
    """T87: una pregunta de la auditoría que no bloquea no impide generar; queda como supuesto declarado."""
    llevar_hasta(ana, proyecto, "arquitectura")
    ia.agregar({"mensaje": "Una duda.", "vacios": [{
        "etapa": "producto", "descripcion": "No se define qué ve la persona sin farmacias cerca.",
        "pregunta": "¿Qué ve la persona si no hay farmacias cerca?", "opciones": ["Un aviso", "Nada"],
    }]})
    pregunta = ana.post(url(proyecto, "/preparacion")).json()["preguntas_nuevas"][0]
    assert ana.post(url(proyecto, "/exportaciones")).status_code == 201
    preguntas = {p["codigo"]: p for p in ana.get(url(proyecto, "/preguntas")).json()}
    assert preguntas[pregunta["codigo"]]["estado"] == "descartada"
    espec = ana.get(url(proyecto, "/exportaciones")).json()[0]
    texto = ana.get(url(proyecto, f"/exportaciones/{espec['id']}/archivos/especificacion-producto.md")).text
    assert "Se asume: Un aviso." in texto


def test_reabrir_una_etapa_pide_auditar_de_nuevo(ana, proyecto):
    llevar_hasta(ana, proyecto, "arquitectura")
    ana.post(url(proyecto, "/preparacion"))
    assert ana.get(url(proyecto, "/ideator")).json()["preparacion_al_dia"] is True
    assert ana.post(url(proyecto, "/etapas/arquitectura/reabrir")).status_code == 200
    assert ana.get(url(proyecto, "/ideator")).json()["preparacion_al_dia"] is False


def test_forzar_omite_solo_la_auditoria_vieja(ana, proyecto):
    llevar_hasta(ana, proyecto, "arquitectura")
    assert ana.post(url(proyecto, "/exportaciones"), json={"forzar": True}).status_code == 201


def test_preparacion_antes_de_la_revision_es_409(ana, proyecto):
    r = ana.post(url(proyecto, "/preparacion"))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "PREPARACION_NO_DISPONIBLE"


def test_exportacion_de_otro_proyecto_es_404(ana, beto, proyecto):
    llevar_hasta(ana, proyecto, "arquitectura")
    exportacion = ana.post(url(proyecto, "/exportaciones"), json={"forzar": True}).json()
    otro = beto.post("/proyectos", json={"nombre": "Otro", "idea_inicial": "x"}).json()
    r = beto.get(f"/proyectos/{otro['id']}/exportaciones/{exportacion['id']}/zip")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "EXPORTACION_NO_ENCONTRADA"


def test_catalogo_de_arquitecturas(ana, nuevo_cliente):
    catalogo = ana.get("/arquitecturas-base").json()
    assert len(catalogo) == 5 and {"id", "nombre", "cuando_usar"} <= set(catalogo[0])
    assert nuevo_cliente().get("/arquitecturas-base").status_code == 401
