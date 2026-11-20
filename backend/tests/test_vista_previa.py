"""T80: vista previa de los documentos antes de generar, sin guardar nada."""

from conftest import agregar_miembro
from test_ideator import llevar_hasta, url


def test_vista_previa_sin_generar(ana, nuevo_cliente, proyecto):
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    llevar_hasta(ana, proyecto, "arquitectura")
    # Todavía no se puede generar (falta la auditoría), pero sí ver cómo saldrán los documentos
    assert ana.get(url(proyecto, "/ideator")).json()["listo_para_generar"] is False
    r = viewer.get(url(proyecto, "/vista-previa/especificacion-producto.md"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert r.text.startswith("# Especificación del producto: Comparador de Farmacias RM")
    r = viewer.get(url(proyecto, "/vista-previa/arquitectura.md"))
    assert r.status_code == 200 and "## 3. Stack tecnológico" in r.text
    # No crea exportaciones ni cambia la versión del proyecto
    assert ana.get(url(proyecto, "/exportaciones")).json() == []


def test_vista_previa_con_el_proyecto_recien_creado(ana, proyecto):
    r = ana.get(url(proyecto, "/vista-previa/arquitectura.md"))
    assert r.status_code == 200
    assert "# Arquitectura:" in r.text


def test_vista_previa_archivo_inexistente_y_permisos(ana, nuevo_cliente, proyecto):
    assert ana.get(url(proyecto, "/vista-previa/otro.md")).status_code == 404
    ajeno = nuevo_cliente("ajeno@ejemplo.cl", "Ajeno")
    r = ajeno.get(url(proyecto, "/vista-previa/especificacion-producto.md"))
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "SIN_ACCESO"
    assert nuevo_cliente().get(url(proyecto, "/vista-previa/especificacion-producto.md")).status_code == 401
