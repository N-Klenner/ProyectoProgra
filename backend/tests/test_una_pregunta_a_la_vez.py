"""T74: la API muestra una sola pregunta a la vez y solo deja responder esa (T72 en el núcleo).

Reproduce la prueba de Nico: dos preguntas abiertas a la vez en pantalla (P-005 y P-006), y P-004, una
«contradicción» que la propia IA decía que no era tal (T73).
"""


def url(proyecto, ruta=""):
    return f"/proyectos/{proyecto['id']}{ruta}"


INICIO = {
    "mensaje": "Hola.",
    "preguntas_nuevas": [
        {"texto": "¿Quién es el usuario principal?", "bloqueante": False},
        {"texto": "¿Los usuarios necesitan cuenta?", "bloqueante": False},
        {"texto": "¿De dónde salen los precios?", "bloqueante": False},
    ],
}


def _iniciar(ana, proyecto, ia):
    ia.agregar(INICIO)
    r = ana.post(url(proyecto, "/ideator/iniciar"))
    assert r.status_code == 200, r.text
    return r.json()


def test_el_inicio_deja_una_en_pantalla_y_dos_en_espera(ana, proyecto, ia):
    turno = _iniciar(ana, proyecto, ia)
    assert turno["resumen"]["pregunta_en_pantalla"] == "P-001"
    assert turno["resumen"]["preguntas_en_espera"] == 2
    assert ana.get(url(proyecto, "/ideator")).json()["pregunta_en_pantalla"] == "P-001"


def test_solo_se_responde_la_que_esta_en_pantalla(ana, proyecto, ia):
    _iniciar(ana, proyecto, ia)
    r = ana.post(url(proyecto, "/preguntas/P-002/responder"), json={"respuesta": "Sin cuenta"})
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "PREGUNTA_EN_ESPERA"
    assert r.json()["error"]["detalles"] == {"pregunta_en_pantalla": "P-001"}
    assert len(ia.llamadas) == 1  # no se llamó a la IA


def test_al_responder_aparece_la_siguiente(ana, proyecto, ia):
    _iniciar(ana, proyecto, ia)
    ia.agregar({"mensaje": "Anotado."})
    r = ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Cualquier persona de la RM"})
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["pregunta_en_pantalla"] == "P-002"
    assert r.json()["resumen"]["preguntas_en_espera"] == 1


def test_la_ia_retira_una_que_ya_no_aplica(ana, proyecto, ia):
    _iniciar(ana, proyecto, ia)
    ia.agregar({
        "mensaje": "Anotado.",
        "preguntas_retiradas": [{"id": "P-002", "motivo": "Dijiste que nadie se registra."}],
    })
    r = ana.post(url(proyecto, "/preguntas/P-001/responder"), json={"respuesta": "Cualquiera, sin registrarse"})
    turno = r.json()
    assert turno["preguntas_retiradas"] == ["P-002"]
    assert turno["resumen"]["pregunta_en_pantalla"] == "P-003"
    p2 = next(p for p in ana.get(url(proyecto, "/preguntas")).json() if p["codigo"] == "P-002")
    assert (p2["estado"], p2["respuesta"]) == ("descartada", "Ya no aplica: Dijiste que nadie se registra.")


def test_la_ia_no_agrega_preguntas_con_la_fila_llena(ana, proyecto, ia):
    _iniciar(ana, proyecto, ia)
    ia.agregar({"mensaje": "ok", "preguntas_nuevas": [
        {"texto": "¿Quieres un mapa con las farmacias?", "bloqueante": False},
        {"texto": "¿Calculamos el tiempo para llegar?", "bloqueante": False},
    ]})
    turno = ana.post(url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Hola"}).json()
    assert turno["preguntas_nuevas"] == []
    assert turno["resumen"]["preguntas_en_espera"] == 2


def test_p004_no_llega_a_la_pantalla(ana, proyecto, ia):
    ia.agregar({"mensaje": "ok", "contradicciones": [{
        "descripcion": (
            "El usuario reafirma el problema de comparar precios y verificar stock, lo cual ya estaba registrado. "
            "No hay contradicción real, solo confirmación."
        ),
        "sugerencia": "No requiere acción correctiva.",
        "severidad": "error",
    }]})
    turno = ana.post(
        url(proyecto, "/etapas/producto/mensajes"), json={"contenido": "Quiero comparar precios y ver el stock"}
    ).json()
    assert turno["contradicciones"] == []
    # T107: con Producto vacío, en pantalla queda la pregunta de cobertura del programa, nunca la contradicción.
    preguntas = ana.get(url(proyecto, "/preguntas")).json()
    assert not any(p["texto"].startswith("Contradicción") for p in preguntas)
    assert [p["campo_afectado"] for p in preguntas] == ["problema"]  # T129: la escribe la IA (o la de respaldo)
