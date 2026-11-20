"""El owner da por cumplido a mano un pendiente de "Para aprobar" (T50)."""

import copy

from sqlalchemy import select

from app.modelos import RegistroAuditoria

from conftest import agregar_miembro
from datos_ideator import ARTEFACTOS
from test_ideator import ORDEN, url

NOMBRE = "Falta el nombre del producto."
FUERA_MVP = "Falta lo que queda fuera del MVP."
# Así aparece en problemas_para_generar (T45 antepone la etapa).
FUERA_MVP_GENERAR = "Pendiente de Producto: Falta lo que queda fuera del MVP."


def marcar(cliente, proyecto, texto, cumplido=True, tipo="producto", version=None):
    if version is None:
        version = cliente.get(url(proyecto, f"/etapas/{tipo}")).json()["version"]
    return cliente.put(url(proyecto, f"/etapas/{tipo}/requisitos"), json={"texto": texto, "cumplido": cumplido, "version": version})


def requisito(cliente, proyecto, texto, tipo="producto"):
    return next(r for r in cliente.get(url(proyecto, f"/etapas/{tipo}")).json()["requisitos"] if r["texto"] == texto)


def acciones(app, accion):
    with app.state.fabrica_sesiones() as db:
        return db.scalars(
            select(RegistroAuditoria.detalle).where(RegistroAuditoria.accion == accion).order_by(RegistroAuditoria.creado_en)
        ).all()


def test_los_pendientes_se_listan_sin_marca(ana, proyecto):
    r = requisito(ana, proyecto, NOMBRE)
    assert r == {"texto": NOMBRE, "cumplido_a_mano": False, "marcable": True, "marcado_por": None, "marcado_en": None}


def test_el_owner_marca_y_desmarca_con_auditoria(app, ana, proyecto):
    r = marcar(ana, proyecto, NOMBRE)
    assert r.status_code == 200, r.text
    marcado = next(x for x in r.json()["requisitos"] if x["texto"] == NOMBRE)
    assert marcado["cumplido_a_mano"] is True and marcado["marcado_por"] == "Ana" and marcado["marcado_en"]
    # Marcar dos veces no duplica nada
    assert marcar(ana, proyecto, NOMBRE).status_code == 200
    assert acciones(app, "requisito_marcado") == [{"detalle": NOMBRE}]

    r = marcar(ana, proyecto, NOMBRE, cumplido=False)
    assert r.status_code == 200
    assert requisito(ana, proyecto, NOMBRE)["cumplido_a_mano"] is False
    assert acciones(app, "requisito_desmarcado") == [{"detalle": NOMBRE}]


def test_solo_el_owner_puede_marcar(ana, beto, nuevo_cliente, proyecto):
    editor = nuevo_cliente("ed@ejemplo.cl", "Edi")
    viewer = nuevo_cliente("vi@ejemplo.cl", "Vi")
    agregar_miembro(ana, editor, proyecto["id"], "editor")
    agregar_miembro(ana, viewer, proyecto["id"], "viewer")
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    cuerpo = {"texto": NOMBRE, "cumplido": True, "version": version}
    ruta = url(proyecto, "/etapas/producto/requisitos")

    assert nuevo_cliente().put(ruta, json=cuerpo).status_code == 401
    r = ana.put("/proyectos/00000000-0000-0000-0000-000000000000/etapas/producto/requisitos", json=cuerpo)
    assert r.status_code == 404
    r = beto.put(ruta, json=cuerpo)  # no es miembro
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "SIN_ACCESO"
    for cliente in (editor, viewer):
        r = cliente.put(ruta, json=cuerpo)
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "ROL_INSUFICIENTE"
    # Todos los miembros ven la marca, aunque no puedan cambiarla
    assert marcar(ana, proyecto, NOMBRE).status_code == 200
    assert requisito(viewer, proyecto, NOMBRE)["cumplido_a_mano"] is True


def test_version_desactualizada_es_409(ana, proyecto):
    vieja = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    artefacto = {**ARTEFACTOS["producto"], "nombre_producto": ""}
    assert ana.put(url(proyecto, "/etapas/producto/artefacto"), json={"artefacto": artefacto, "version": vieja}).status_code == 200
    r = marcar(ana, proyecto, NOMBRE, version=vieja)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "VERSION_DESACTUALIZADA"
    assert r.json()["error"]["detalles"]["version_actual"] == vieja + 1
    assert marcar(ana, proyecto, NOMBRE).status_code == 200


def test_no_se_marca_lo_que_no_es_pendiente(ana, proyecto, ia):
    r = marcar(ana, proyecto, "Cualquier texto inventado.")
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "REQUISITO_NO_MARCABLE"
    # Una pregunta bloqueante nunca se salta con una marca
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Web o móvil?", "bloqueante": True, "motivo": "Cambia todo el producto."}]})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"})
    bloqueante = next(f for f in ana.get(url(proyecto, "/etapas/producto")).json()["faltantes_para_aprobar"] if "P-001" in f)
    r = marcar(ana, proyecto, bloqueante)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "REQUISITO_NO_MARCABLE"


def test_etapa_bloqueada_no_tiene_requisitos(ana, proyecto):
    assert ana.get(url(proyecto, "/etapas/datos")).json()["requisitos"] == []
    r = marcar(ana, proyecto, "Falta al menos una entidad.", tipo="datos")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "ETAPA_SIN_REQUISITOS"


def test_lo_marcado_deja_de_impedir_generar(ana, proyecto):
    # Producto sin "lo que queda fuera del MVP": desde T45 se aprueba igual, pero queda pendiente.
    producto = copy.deepcopy(ARTEFACTOS["producto"])
    producto["mvp_excluye"] = []
    for tipo in ORDEN:
        version = ana.get(url(proyecto, f"/etapas/{tipo}")).json()["version"]
        artefacto = producto if tipo == "producto" else ARTEFACTOS[tipo]
        assert ana.put(url(proyecto, f"/etapas/{tipo}/artefacto"), json={"artefacto": artefacto, "version": version}).status_code == 200
        assert ana.post(url(proyecto, f"/etapas/{tipo}/aprobar")).status_code == 200
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert FUERA_MVP_GENERAR in resumen["problemas_para_generar"]
    assert resumen["etapas"][0]["pendientes"] == 1

    # Se marca en la etapa Producto, ya aprobada
    assert marcar(ana, proyecto, FUERA_MVP).status_code == 200
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert FUERA_MVP_GENERAR not in resumen["problemas_para_generar"]
    assert resumen["etapas"][0]["pendientes"] == 0  # el contador del riel no cuenta lo marcado
    r = ana.post(url(proyecto, "/exportaciones"), json={"forzar": True})
    assert r.status_code == 201, r.text

    # Al desmarcar vuelve a impedir generar
    assert marcar(ana, proyecto, FUERA_MVP, cumplido=False).status_code == 200
    r = ana.post(url(proyecto, "/exportaciones"), json={"forzar": True})
    assert r.status_code == 409 and FUERA_MVP_GENERAR in r.json()["error"]["detalles"]
