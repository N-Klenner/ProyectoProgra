"""T137: errores de la corrida de 0 a 100 de la lavandería (22-11) que pasan por la API."""

from test_ideator import url


def test_e1_la_nota_del_turno_queda_guardada_con_el_mensaje(ana, proyecto, ia):
    """Errores 1 y 14: al recargar (o si Vercel cortó la respuesta) la nota se lee con los mensajes."""
    ia.agregar({
        "mensaje": "Corregí el resumen y el contexto.",
        "cambios": [
            {"campo": "resumen", "respaldo": "una web para reservar", "valor": "Una web para reservar canchas."},
            {"campo": "contexto", "respaldo": "una cita que nadie escribió nunca", "valor": "Marte"},
        ],
    })
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Es una web para reservar canchas."})
    assert r.status_code == 200, r.text
    assert "No se guardó: Contexto" in r.json()["mensaje"]
    ultimo = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()[-1]
    assert ultimo["rol"] == "asistente" and "No se guardó: Contexto" in ultimo["contenido"]
    assert ultimo["nota"]["cambios"] and any(d.startswith("contexto:") for d in ultimo["nota"]["campos_descartados"])


def test_e6_el_mismo_pedido_no_se_hace_dos_veces(ana, proyecto, ia):
    """Error 6: Vercel cortó con 502 a los 120 s, la interfaz devolvía el texto al cuadro y al reenviarlo el turno se
    hacía otra vez. Con el número de pedido, la segunda vez se devuelve el mismo resultado sin llamar a la IA."""
    ia.agregar({"mensaje": "Entendido, una web de reservas."})
    cabecera = {"X-Pedido-Id": "pedido-0001-abcd"}
    primero = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Una web de reservas."}, headers=cabecera)
    assert primero.status_code == 200, primero.text
    segundo = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Una web de reservas."}, headers=cabecera)
    assert segundo.status_code == 200 and segundo.json()["mensaje"] == primero.json()["mensaje"]
    mensajes = ana.get(url(proyecto, "/etapas/producto/mensajes")).json()
    assert sum(m["contenido"] == "Una web de reservas." for m in mensajes) == 1


def test_e6_la_interfaz_recupera_el_resultado_de_un_pedido_cortado(ana, proyecto, ia):
    ia.agregar({"mensaje": "Listo."})
    ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}, headers={"X-Pedido-Id": "pedido-0002-abcd"})
    estado = ana.get(url(proyecto, "/pedidos/pedido-0002-abcd")).json()
    assert estado["estado"] == "listo" and estado["resultado"]["mensaje"] == "Listo."
    assert ana.get(url(proyecto, "/pedidos/otro-pedido-que-no-llego")).json() == {"estado": "desconocido"}


def test_e6_un_pedido_que_fallo_devuelve_el_mismo_error(ana, proyecto, ia):
    ia.agregar("no es json", "tampoco", "nada")  # tres respuestas inservibles: IA_RESPUESTA_INVALIDA
    r = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}, headers={"X-Pedido-Id": "pedido-0003-abcd"})
    assert r.status_code >= 400
    estado = ana.get(url(proyecto, "/pedidos/pedido-0003-abcd")).json()
    assert estado["estado"] == "error" and estado["error"]["codigo"] == r.json()["error"]["codigo"]


def test_e15_el_editor_recibe_la_forma_de_la_etapa(ana, proyecto):
    """Error 15: «Editar a mano» arma un formulario con el esquema de la etapa (antes solo había JSON crudo)."""
    r = ana.get(url(proyecto, "/etapas/producto/esquema"))
    assert r.status_code == 200
    esquema = r.json()
    assert "nombre_producto" in esquema["properties"] and "$defs" in esquema


def test_e15_el_422_de_la_edicion_manual_se_explica_en_palabras_del_cliente(ana, proyecto):
    version = ana.get(url(proyecto, "/etapas/producto")).json()["version"]
    r = ana.put(url(proyecto, "/etapas/producto/artefacto"), json={
        "artefacto": {"usuarios": [{"id": "U-01"}], "plataformas": "web"}, "version": version,
    })
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["mensaje"] == "No se pudo guardar: revisa estos datos."
    assert "Usuarios › U-01 › Nombre: falta completarlo." in error["detalles"]
    assert "Plataformas: tiene que ser una lista." in error["detalles"]
    assert not any("Field required" in d or "Input should" in d for d in error["detalles"])
