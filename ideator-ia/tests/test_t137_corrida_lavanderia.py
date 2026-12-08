"""T137: los 15 errores de la corrida de 0 a 100 de la lavandería (22-11, ThinkIT publicado con Qwen).

Cada sección es un error del informe, en el mismo orden, y cada prueba falla con el código de T136 y pasa con el
de T137. A propósito, los ejemplos son de rubros distintos al de la corrida (préstamo de herramientas, clases de
yoga, un taller de bicicletas): lo que se prueba es la forma de la falla, no el contenido de la lavandería.
"""

from __future__ import annotations

import copy

import pytest

from conftest import ARTEFACTOS as BASE
from conftest import completar_hasta
from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import EstadoEtapa, EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.proveedores import ProveedorFalso


def proyecto_herramientas() -> Proyecto:
    """Un proyecto en Producto, ya conversado: préstamo de herramientas entre vecinos."""
    p = Proyecto.nuevo("Presta Herramientas", "Una web para que los vecinos se presten herramientas.")
    p.guardar_artefacto(Etapa.PRODUCTO, ARTEFACTOS[Etapa.PRODUCTO].model_validate({
        "nombre_producto": "Presta Herramientas",
        "resumen": "Web para prestar herramientas entre vecinos.",
        "recorrido_principal": [
            "El sistema asigna la herramienta disponible más cercana",
            "El vecino recibe una notificación",
            "El vecino retira la herramienta",
        ],
        "mvp_incluye": ["Pedir herramientas", "Notificaciones automáticas"],
        "plataformas": ["web"],
    }).model_dump(mode="json"), "base")
    return p


def proyecto_en(etapa: Etapa) -> Proyecto:
    """Proyecto con todo aprobado hasta la etapa anterior a `etapa`, que queda en curso."""
    from ideator.esquemas.comunes import ORDEN_ETAPAS

    p = Proyecto.nuevo("Taller", "Reservar hora en un taller de bicicletas.")
    return completar_hasta(p, ORDEN_ETAPAS[ORDEN_ETAPAS.index(etapa) - 1])


# ---------------------------------------------------------------------------
# Error 1 · «Corregí…» con el cambio descartado, sin aviso en pantalla
# ---------------------------------------------------------------------------


def test_e1_guardo_una_parte_el_mensaje_dice_que_no_se_guardo_el_resto():
    """El caso de la captura A: la IA corrige dos cosas, una se guarda y la otra se descarta por la cita. Antes el
    mensaje seguía diciendo «Corregí…» sin ninguna advertencia escrita."""
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "Corregí dos detalles:\n1) Cambié el recorrido principal.\n2) Saqué las notificaciones del MVP.",
        "cambios": [
            {"campo": "mvp_incluye", "respaldo": "sin notificaciones", "valor": ["Pedir herramientas"]},
            {"campo": "recorrido_principal", "respaldo": "texto que nadie escribió jamás aquí", "valor": ["Otro paso"]},
        ],
    })
    r = Orquestador(p, falso).turno("Quita las notificaciones: sin notificaciones en esta versión.")
    assert r.campos_cambiados == ["mvp_incluye"]
    assert "Ojo: no todo lo que digo arriba quedó guardado" in r.mensaje
    assert "Recorrido principal" in r.mensaje
    assert p.mensajes[-1].contenido == r.mensaje  # queda escrito en la conversación, no solo en la nota


@pytest.mark.parametrize("dicho", [
    "Corregí el recorrido principal.",
    "Cambié 'Sistema asigna' por 'Vecino elige'.",
    "Eliminé las notificaciones del recorrido.",
    "He restaurado los endpoints faltantes (EP-01 a EP-09).",
    "He reconstruido la API completa con los 13 endpoints.",
])
def test_e1_si_no_se_guardo_nada_no_dice_que_corrigio(dicho):
    """T132 solo reconocía «registré», «anoté», «guardé», «actualicé» y «agregué»."""
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    falso.agregar({"mensaje": f"{dicho} Sigamos.", "cambios": [
        {"campo": "recorrido_principal", "respaldo": "algo que el usuario nunca escribió en ningún lado", "valor": ["X"]},
    ]})
    r = Orquestador(p, falso).turno("Revisa el recorrido.")
    assert r.campos_cambiados == []
    assert dicho not in r.mensaje


def test_e1_subjuntivo_no_se_confunde_con_lo_que_hizo_la_ia():
    from ideator.orquestador.completitud import afirma_registro

    assert not afirma_registro("¿Quieres que el vecino cambie la franja?")
    assert afirma_registro("Cambié el estado inicial a «pedido».")


def test_e1_la_nota_del_turno_queda_guardada_con_el_mensaje():
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Listo.", "cambios": [
        {"campo": "plataformas", "respaldo": "también en Android", "valor": ["web", "Android"]},
        {"campo": "resumen", "respaldo": "nadie escribió esta cita inventada", "valor": "Otro"},
    ]})
    Orquestador(p, falso).turno("Que funcione también en Android.")
    nota = p.mensajes[-1].nota
    assert nota and nota["cambios"] and any("Android" in c["texto"] for c in nota["cambios"])
    assert any(d.startswith("resumen:") for d in nota["campos_descartados"])


# ---------------------------------------------------------------------------
# Error 14 · el Constructor no mostraba «Quedó guardado en Lo definido»
# ---------------------------------------------------------------------------


def test_e14_la_propuesta_tambien_anota_lo_que_quedo_guardado():
    p = proyecto_en(Etapa.DATOS)
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Propuse el modelo.", "artefacto": BASE[Etapa.DATOS]})
    r = Orquestador(p, falso).proponer()
    assert r.cambios, "la propuesta no calculaba los cambios"
    assert p.mensajes[-1].nota and p.mensajes[-1].nota["cambios"]


# ---------------------------------------------------------------------------
# Error 2 · se borra lo ya definido sin que se pida
# ---------------------------------------------------------------------------

def _tabla(nombre: str) -> dict:
    return {"nombre": nombre, "atributos": [{"nombre": "id", "tipo": "BIGINT", "pk": True, "nulo": False}]}


def _endpoint(n: int, metodo: str, ruta: str) -> dict:
    return {"id": f"EP-{n:02d}", "metodo": metodo, "ruta": ruta, "descripcion": f"Endpoint {n}",
            "respuestas": [{"codigo": 200, "cuando": "ok"}]}


TABLAS_YOGA = [_tabla("alumnas"), _tabla("profesoras"), _tabla("clases"), _tabla("configuracion")]
ENDPOINTS_YOGA = [_endpoint(i, "GET", f"/api/recurso{i}") for i in range(1, 10)]


def _en_curso(etapa: Etapa, artefacto: dict) -> tuple[Proyecto, ProveedorFalso, Orquestador]:
    p = proyecto_en(etapa)
    p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(artefacto).model_dump(mode="json"), "base")
    falso = ProveedorFalso()
    return p, falso, Orquestador(p, falso)


@pytest.mark.parametrize("mensaje", [
    # Las palabras «cambiar» y «solo» apagaban la protección de T133/T136 para todo el turno.
    "Agrega los endpoints para cambiar el estado de una clase y en los que son solo para un rol agrega la respuesta 403.",
    "Faltan endpoints: el de ver el precio actual. Corrige también las respuestas de error.",
])
def test_e2_agregar_endpoints_no_borra_los_anteriores(mensaje):
    p, falso, orq = _en_curso(Etapa.API, {**BASE[Etapa.API], "endpoints": ENDPOINTS_YOGA})
    nuevos = [_endpoint(10, "PATCH", "/api/clases/{id}/estado"), _endpoint(11, "GET", "/api/precio")]
    falso.agregar({"mensaje": "Agregué EP-10 y EP-11.", "cambios": [{"campo": "endpoints", "valor": nuevos}]})
    orq.turno(mensaje)
    ids = [e["id"] for e in p.etapas[Etapa.API].artefacto["endpoints"]]
    assert ids[:9] == [f"EP-{i:02d}" for i in range(1, 10)] and {"EP-10", "EP-11"} <= set(ids)


def test_e2_un_elemento_suelto_no_reemplaza_la_lista_completa():
    """«Agrega la dueña y el teléfono»: la IA mandó la tabla modificada como objeto, no como lista. El ajuste de forma
    de T109 la convertía en una lista de un elemento y quedaban solo «clases»."""
    p, falso, orq = _en_curso(Etapa.DATOS, {**BASE[Etapa.DATOS], "entidades": TABLAS_YOGA, "relaciones": []})
    clases = {**_tabla("clases"), "atributos": [*_tabla("clases")["atributos"], {"nombre": "telefono", "tipo": "VARCHAR(20)"}]}
    falso.agregar({"mensaje": "Agregué el teléfono.", "cambios": [{"campo": "entidades", "valor": clases}]})
    orq.turno("Agrega el teléfono de contacto en clases.")
    nombres = [e["nombre"] for e in p.etapas[Etapa.DATOS].artefacto["entidades"]]
    assert nombres == ["alumnas", "profesoras", "clases", "configuracion"]
    assert any(a["nombre"] == "telefono" for a in p.etapas[Etapa.DATOS].artefacto["entidades"][2]["atributos"])


def test_e2_nombrar_una_tabla_sin_pedir_quitarla_no_la_borra():
    p, falso, orq = _en_curso(Etapa.DATOS, {**BASE[Etapa.DATOS], "entidades": TABLAS_YOGA, "relaciones": []})
    falso.agregar({"mensaje": "Listo.", "cambios": [{"campo": "entidades", "valor": [_tabla("clases"), _tabla("duena")]}]})
    orq.turno("Agrega la dueña; las alumnas y las profesoras ya están bien.")
    nombres = {e["nombre"] for e in p.etapas[Etapa.DATOS].artefacto["entidades"]}
    assert nombres == {"alumnas", "profesoras", "clases", "configuracion", "duena"}


def test_e2_si_se_pide_quitar_una_tabla_se_quita():
    p, falso, orq = _en_curso(Etapa.DATOS, {**BASE[Etapa.DATOS], "entidades": TABLAS_YOGA, "relaciones": []})
    resto = [t for t in TABLAS_YOGA if t["nombre"] != "configuracion"]
    falso.agregar({"mensaje": "Quité configuracion.", "cambios": [{"campo": "entidades", "valor": resto}]})
    orq.turno("Quita la tabla configuracion, no hace falta.")
    assert "configuracion" not in {e["nombre"] for e in p.etapas[Etapa.DATOS].artefacto["entidades"]}


def test_e2_la_propuesta_completa_no_vacia_lo_que_ya_estaba():
    """Captura B: «Pedir una propuesta completa» dejó las convenciones vacías y perdió endpoints."""
    p, falso, orq = _en_curso(Etapa.API, {**BASE[Etapa.API], "endpoints": ENDPOINTS_YOGA})
    p.mensajes.append(__import__("ideator.esquemas.comunes", fromlist=["Mensaje"]).Mensaje(rol="usuario", etapa=Etapa.API, contenido="hola"))
    propuesta = {"convenciones": {"ruta_base": None, "formato": "", "formato_error": None},
                 "endpoints": [_endpoint(1, "GET", "/api/recurso1"), _endpoint(12, "POST", "/api/reservas")]}
    falso.agregar({"mensaje": "Reconstruí la API.", "artefacto": propuesta})
    r = orq.proponer()
    api = p.etapas[Etapa.API].artefacto
    assert api["convenciones"]["ruta_base"] == BASE[Etapa.API]["convenciones"]["ruta_base"]
    assert api["convenciones"]["formato_error"] == BASE[Etapa.API]["convenciones"]["formato_error"]
    assert {f"EP-{i:02d}" for i in range(1, 10)} | {"EP-12"} == {e["id"] for e in api["endpoints"]}
    assert any(": se mantuvo «" in d for d in r.campos_descartados)


# ---------------------------------------------------------------------------
# Error 3 · las correcciones por chat se rechazaban por la verificación de la cita
# ---------------------------------------------------------------------------

CORRECCION = (
    "En el recorrido todavía aparece «El sistema asigna la herramienta disponible más cercana». Cámbialo: el vecino "
    "elige la herramienta y el día de retiro, y no hay notificaciones."
)


PASOS_VIEJOS = ["El vecino lleva la herramienta a su casa", "El vecino devuelve la herramienta limpia"]


@pytest.mark.parametrize("cita", [
    # La IA cita el valor completo, que mezcla pasos dichos en otros mensajes con el pedido de este: no hay un solo
    # texto del usuario que tenga el 80 % de esas palabras.
    "; ".join(["El vecino elige la herramienta y el día de retiro", *PASOS_VIEJOS]),
    # O lo parafrasea con sus palabras.
    "vecino selecciona herramienta y fecha",
])
def test_e3_la_correccion_pedida_con_otras_palabras_se_guarda(cita):
    from ideator.esquemas.comunes import Mensaje

    p = proyecto_herramientas()
    p.etapas[Etapa.PRODUCTO].artefacto["recorrido_principal"] = [
        "El sistema asigna la herramienta disponible más cercana", *PASOS_VIEJOS,
    ]
    for texto in ("Después se la lleva a su casa.", "Al final la devuelve limpia."):  # dichos en otros turnos
        p.mensajes.append(Mensaje(rol="usuario", etapa=Etapa.PRODUCTO, contenido=texto))
    falso = ProveedorFalso()
    nuevo = ["El vecino elige la herramienta y el día de retiro", *PASOS_VIEJOS]
    falso.agregar({"mensaje": "Corregí el recorrido.", "cambios": [
        {"campo": "recorrido_principal", "respaldo": cita, "valor": nuevo},
    ]})
    r = Orquestador(p, falso).turno(CORRECCION)
    assert r.campos_cambiados == ["recorrido_principal"], r.campos_descartados
    assert p.etapas[Etapa.PRODUCTO].artefacto["recorrido_principal"] == nuevo


def test_e3_quitar_un_elemento_no_necesita_cita():
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Saqué las notificaciones.", "cambios": [
        {"campo": "mvp_incluye", "respaldo": "elimina notificaciones automaticas del mvp", "valor": ["Pedir herramientas"]},
    ]})
    Orquestador(p, falso).turno("Sin notificaciones en esta versión.")
    assert p.etapas[Etapa.PRODUCTO].artefacto["mvp_incluye"] == ["Pedir herramientas"]


@pytest.mark.parametrize("valor", [
    ["El vecino paga con tarjeta en la app", "El vecino retira la herramienta"],  # dato inventado
    "Valparaíso",
])
def test_e3_lo_inventado_sigue_sin_guardarse(valor):
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    campo = "recorrido_principal" if isinstance(valor, list) else "contexto"
    falso.agregar({"mensaje": "Listo.", "cambios": [{"campo": campo, "respaldo": "pago con tarjeta en Valparaíso", "valor": valor}]})
    r = Orquestador(p, falso).turno(CORRECCION)
    assert r.campos_cambiados == []


# ---------------------------------------------------------------------------
# Error 4 · la IA antepone la etapa al campo y el programa lo descartaba
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("etapa_ia, campo", [
    ("2 de 7, Modelo de datos", "entidades+"),  # copia del encabezado «ETAPA ACTUAL: 2 de 7, Modelo de datos»
    ("Modelo de datos", "entidades+"),
    (None, "2 de 7, Modelo de datos.entidades+"),
    (None, "2.entidades+"),
])
def test_e4_la_etapa_actual_escrita_de_otra_forma_se_reconoce(etapa_ia, campo):
    p, falso, orq = _en_curso(Etapa.DATOS, {**BASE[Etapa.DATOS], "entidades": TABLAS_YOGA, "relaciones": []})
    falso.agregar({"mensaje": "Agregué pagos.", "cambios": [{"etapa": etapa_ia, "campo": campo, "valor": [_tabla("pagos")]}]})
    r = orq.turno("Agrega una tabla de pagos.")
    assert "pagos" in {e["nombre"] for e in p.etapas[Etapa.DATOS].artefacto["entidades"]}, r.campos_descartados


def test_e4_otra_etapa_sigue_sin_poder_modificarse():
    p, falso, orq = _en_curso(Etapa.DATOS, {**BASE[Etapa.DATOS], "entidades": TABLAS_YOGA, "relaciones": []})
    falso.agregar({"mensaje": "Listo.", "cambios": [{"campo": "6.estructura_repositorio", "valor": []}]})
    r = orq.turno("Agrega una tabla de pagos.")
    assert any("solo se modifica la etapa actual" in d for d in r.campos_descartados)


def test_e4_el_campo_con_numero_de_etapa_en_arquitectura():
    p, falso, orq = _en_curso(Etapa.ARQUITECTURA, BASE[Etapa.ARQUITECTURA])
    falso.agregar({"mensaje": "Agregué la carpeta.", "cambios": [
        {"campo": "6.estructura_repositorio+", "valor": [{"ruta": "docs/", "proposito": "Documentación"}]},
    ]})
    orq.turno("Agrega una carpeta docs para la documentación.")
    rutas = [r["ruta"] for r in p.etapas[Etapa.ARQUITECTURA].artefacto["estructura_repositorio"]]
    assert "docs/" in rutas


def test_e4_un_campo_mas_sin_nombre_va_a_la_unica_lista_que_calza():
    p, falso, orq = _en_curso(Etapa.PRUEBAS, BASE[Etapa.PRUEBAS])
    caso = copy.deepcopy(BASE[Etapa.PRUEBAS]["casos"][0])
    caso["id"] = "PR-90"
    caso["dado"] = f"{caso['dado']} (otra vez, con otros datos)"
    falso.agregar({"mensaje": "Agregué una prueba.", "cambios": [{"campo": "+", "valor": [caso]}]})
    orq.turno("Agrega otra prueba igual con otros datos.")
    assert "PR-90" in {c["id"] for c in p.etapas[Etapa.PRUEBAS].artefacto["casos"]}


# ---------------------------------------------------------------------------
# Error 5 · la consulta de la Revisión excedía el contexto de Qwen (26.554 de 24.576 tokens)
# ---------------------------------------------------------------------------


def proyecto_grande_en_revision() -> Proyecto:
    """Un proyecto del tamaño de la corrida: 80 supuestos (muchos repetidos), 40 preguntas y 20 endpoints."""
    from ideator.esquemas.comunes import Mensaje

    p = proyecto_en(Etapa.REVISION)
    api = copy.deepcopy(p.etapas[Etapa.API].artefacto)
    largo = "Devuelve el detalle completo con todos sus campos, validaciones y mensajes de error explicados. " * 4
    api["endpoints"] = [
        {**_endpoint(i, "GET", f"/api/recurso{i}"), "descripcion": largo, "cuerpo_ejemplo": "{" + '"x": 1,' * 60 + "}"}
        for i in range(1, 21)
    ]
    p.etapas[Etapa.API].artefacto = api
    for i in range(80):
        p.agregar_supuesto(Etapa.API, f"Supuesto {i % 30}: se asume un comportamiento habitual para este detalle técnico del sistema, "
                                      "documentado para que la IA implementadora no tenga que adivinarlo.")
    for i in range(40):
        q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=f"¿Pregunta número {i} sobre el negocio?")
        q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "Una respuesta larga del equipo con muchos detalles. " * 8
    for i in range(10):
        p.mensajes.append(Mensaje(rol="usuario", etapa=Etapa.REVISION, contenido="Mensaje largo del equipo. " * 60))
        p.mensajes.append(Mensaje(rol="asistente", etapa=Etapa.REVISION, contenido="Respuesta larga de ThinkIT. " * 60))
    return p


def test_e5_la_consulta_de_la_revision_cabe_en_el_contexto(monkeypatch):
    from ideator.prompts.constructor import construir_mensajes, construir_sistema, estimar_tokens, presupuesto_tokens

    monkeypatch.setenv("IDEATOR_CONTEXTO_TOKENS", "24576")
    p = proyecto_grande_en_revision()
    sistema = construir_sistema(Etapa.REVISION)
    sin_tope = construir_mensajes(p, Etapa.REVISION, "Respuesta a P-021: un mensaje directo", 8, presupuesto=10**9)
    assert estimar_tokens(sistema, *(m["content"] for m in sin_tope)) > presupuesto_tokens()  # el caso de la corrida
    mensajes = construir_mensajes(p, Etapa.REVISION, "Respuesta a P-021: un mensaje directo", 8)
    assert estimar_tokens(sistema, *(m["content"] for m in mensajes)) <= presupuesto_tokens()
    final = mensajes[-1]["content"]
    assert all(f"EP-{i:02d}" in final for i in range(1, 21))  # lo que decide la especificación no se quita
    assert "Respuesta a P-021: un mensaje directo" in final


def test_e5_un_proyecto_chico_no_se_recorta():
    from ideator.prompts.constructor import construir_mensajes

    p = proyecto_en(Etapa.REVISION)
    assert construir_mensajes(p, Etapa.REVISION, "hola") == construir_mensajes(p, Etapa.REVISION, "hola", presupuesto=10**9)


def test_e5_si_la_ia_falla_en_la_revision_la_respuesta_no_se_pierde():
    from ideator.proveedores.base import ErrorProveedor

    p = proyecto_en(Etapa.REVISION)
    q = p.agregar_pregunta(etapa=Etapa.REVISION, texto="¿Qué mensaje ve el cliente si cancela tarde?", origen="preparacion")

    class Excede(ProveedorFalso):
        def generar_json(self, *a, **k):
            raise ErrorProveedor("LM Studio respondió 400: request (26554 tokens) exceeds the available context size (24576)")

    r = Orquestador(p, Excede()).responder(q.id, "No se puede cancelar: ya fue retirado.")
    assert q.estado == EstadoPregunta.RESPONDIDA and q.respuesta == "No se puede cancelar: ya fue retirado."
    assert "quedó tal como la escribiste" in r.mensaje and p.mensajes[-1].contenido == r.mensaje


def test_e5_fuera_de_la_revision_el_error_se_sigue_mostrando():
    from ideator.proveedores.base import ErrorProveedor

    p = proyecto_herramientas()
    q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quiénes usan la web?")

    class Caido(ProveedorFalso):
        def generar_json(self, *a, **k):
            raise ErrorProveedor("No se pudo conectar con LM Studio")

    with pytest.raises(ErrorProveedor):
        Orquestador(p, Caido()).responder(q.id, "Los vecinos")
    assert q.estado == EstadoPregunta.ABIERTA


# ---------------------------------------------------------------------------
# Error 7 · «su origen PANT-03 no existe» con PANT-03 aprobada
# ---------------------------------------------------------------------------


def test_e7_una_prueba_puede_salir_de_una_pantalla_aprobada():
    from ideator.orquestador import origen

    p = proyecto_en(Etapa.PRUEBAS)
    pantalla = p.artefacto(Etapa.FRONTEND).pantallas[0]
    cita = pantalla.proposito or pantalla.nombre
    caso = ARTEFACTOS[Etapa.PRUEBAS].model_fields["casos"].annotation.__args__[0].model_validate({
        "id": "PR-40", "nombre": "La pantalla muestra lo pedido", "tipo": "funcional", "origen": pantalla.id,
        "cita": cita, "componente": pantalla.id, "dado": "Un socio con sesión", "cuando": "abre la pantalla",
        "entonces": "ve la información",
    })
    assert origen.motivo_rechazo(caso, origen.fuentes(p)) is None


def test_e7_una_pantalla_que_no_existe_sigue_rechazada():
    from ideator.orquestador import origen

    p = proyecto_en(Etapa.PRUEBAS)
    caso = ARTEFACTOS[Etapa.PRUEBAS].model_fields["casos"].annotation.__args__[0].model_validate({
        "id": "PR-41", "nombre": "x", "origen": "PANT-99", "cita": "algo", "dado": "a", "cuando": "b", "entonces": "c",
    })
    assert "PANT-99 no existe" in origen.motivo_rechazo(caso, origen.fuentes(p))


# ---------------------------------------------------------------------------
# Error 8 · el corte de oraciones partía en el punto de «docker-compose.prod.yml»
# ---------------------------------------------------------------------------


def test_e8_un_punto_dentro_de_un_nombre_de_archivo_no_corta_la_oracion():
    from ideator.orquestador.completitud import quitar_registro_no_hecho

    mensaje = "Agregué docker-compose.prod.yml en la estructura del repositorio. Revisa la versión 1.5 del stack."
    texto, quitadas = quitar_registro_no_hecho(mensaje, hubo_cambios=False)
    assert texto == "Revisa la versión 1.5 del stack."
    assert quitadas == ["Agregué docker-compose.prod.yml en la estructura del repositorio."]


def test_e8_la_falsa_completitud_tampoco_corta_nombres():
    from ideator.orquestador.completitud import quitar_falsa_completitud

    mensaje = "Configuré app.main:app en el comando. La etapa ya está completa."
    texto, _ = quitar_falsa_completitud(mensaje, ["Falta algo"])
    assert texto == "Configuré app.main:app en el comando."


# ---------------------------------------------------------------------------
# Error 9 · contradicciones y repetidos que llegaban a los .md
# ---------------------------------------------------------------------------


def _revision_con(**cambios) -> Proyecto:
    p = proyecto_en(Etapa.REVISION)
    for etapa, artefacto in cambios.items():
        p.etapas[Etapa(etapa)].artefacto = ARTEFACTOS[Etapa(etapa)].model_validate(artefacto).model_dump(mode="json")
    return p


def _advertencias(p: Proyecto) -> list[str]:
    from ideator.orquestador.consistencia import verificar_etapa

    return [x.descripcion for x in verificar_etapa(p, Etapa.REVISION)]


def test_e9_supuestos_repetidos_con_otras_palabras_van_una_vez():
    from ideator.orquestador.documentos import sin_repetidos

    textos = [
        "Logs de error: se asume que los logs de error se guardan en stdout del contenedor.",
        "La ruta base es /api/v1.",
        "Logs de error archivo: se asume que los logs de error se guardan en stdout del contenedor por defecto.",
    ]
    assert sin_repetidos(textos) == textos[1:]


def test_e9_un_supuesto_sobre_una_columna_que_ya_no_existe_no_llega_al_documento():
    from ideator.exportar import contexto_plantillas

    p = proyecto_en(Etapa.REVISION)
    p.agregar_supuesto(Etapa.DATOS, "El campo 'anulada' en la tabla 'sucursal' libera el cupo.")
    p.agregar_supuesto(Etapa.DATOS, "La columna 'cantidad' nunca es negativa.")
    textos = contexto_plantillas(p)["supuestos_diseno"]
    assert not any("anulada" in t for t in textos) and any("'cantidad'" in t for t in textos)
    assert any("«anulada»" in a for a in _advertencias(p))


def test_e9_un_supuesto_del_mismo_tema_que_una_respuesta_avisa_sin_anotar_precedencias():
    # T180: el documento ya no agrega «si dice otra cosa, manda esa respuesta» (la IA implementadora no debe resolver
    # precedencias); queda la advertencia en la Revisión para que el equipo o la IA retire el supuesto.
    from ideator.exportar import contexto_plantillas

    p = proyecto_en(Etapa.REVISION)
    q = p.agregar_pregunta(etapa=Etapa.FRONTEND, texto="¿El alumno debe poder ver el historial de cambios de su reserva?")
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "No, basta con el estado actual."
    p.agregar_supuesto(Etapa.REVISION, "Historial visible: el historial de cambios de la reserva se muestra al alumno.")
    textos = contexto_plantillas(p)["supuestos_revision"]
    assert not any("manda esa respuesta" in t for t in textos)
    assert any(q.id in a for a in _advertencias(p))


def test_e9_las_instrucciones_dicen_que_la_respuesta_manda_sobre_el_supuesto(tmp_path):
    from ideator.exportar import exportar

    p = proyecto_en(Etapa.REVISION)
    rutas = exportar(p, str(tmp_path))
    texto = next(r for r in rutas if "especificacion" in str(r)).read_text(encoding="utf-8")
    assert "1) las decisiones del equipo (sección 16)" in texto  # T180
    assert "Un supuesto nunca anula el cuerpo ni una decisión" in texto


def test_e9_montos_escritos_de_dos_formas():
    p = proyecto_en(Etapa.REVISION)
    p.agregar_supuesto(Etapa.FRONTEND, "Los montos se muestran como $12.500.")
    p.agregar_supuesto(Etapa.REVISION, "Formato de moneda: se asume $12500 sin separador.")
    assert any("dos formas" in a for a in _advertencias(p))


def test_e9_estados_que_la_tabla_no_permite():
    datos = copy.deepcopy(BASE[Etapa.DATOS])
    datos["entidades"].append({
        "nombre": "reserva", "atributos": [{"nombre": "id", "tipo": "BIGINT", "pk": True}, {"nombre": "estado", "tipo": "VARCHAR(12)"}],
        "restricciones": ["CHECK (estado IN ('reservada', 'asistida', 'cancelada'))"],
    })
    api = copy.deepcopy(BASE[Etapa.API])
    api["endpoints"][0]["descripcion"] = "Lista reservas con su estado (ej. 'PENDING')."
    p = _revision_con(datos=datos, api=api)
    assert any("PENDING" in a and "reservada" in a for a in _advertencias(p))


def test_e9_registro_publico_que_crea_dos_tipos_de_usuario():
    producto = copy.deepcopy(BASE[Etapa.PRODUCTO])
    producto["usuarios"] = [{"id": "U-01", "nombre": "Alumna"}, {"id": "U-02", "nombre": "Profesora"}]
    api = copy.deepcopy(BASE[Etapa.API])
    api["endpoints"].append({**_endpoint(30, "POST", "/api/v1/usuarios"), "descripcion": "Registra una alumna o una profesora."})
    p = _revision_con(producto=producto, api=api)
    assert any("EP-30" in a and "no pide sesión" in a for a in _advertencias(p))


def test_e9_el_modulo_del_comando_no_calza_con_la_estructura():
    ar = copy.deepcopy(BASE[Etapa.ARQUITECTURA])
    ar["despliegue"][0].update(imagen="build backend/", comando="python -m uvicorn main:app --port 8000")
    ar["estructura_repositorio"] = [{"ruta": "backend/"}, {"ruta": "backend/app/main.py"}]
    p = _revision_con(arquitectura=ar)
    assert any("app.main:app" in a for a in _advertencias(p))
    ar["despliegue"][0]["comando"] = "python -m uvicorn app.main:app --port 8000"
    p = _revision_con(arquitectura=ar)
    assert not any("arranca" in a for a in _advertencias(p))


def test_e9_un_servicio_externo_que_no_esta_en_las_integraciones():
    p = proyecto_en(Etapa.REVISION)
    p.agregar_supuesto(Etapa.REVISION, "La comuna se valida con un servicio georreferenciado simple.")
    assert any("integraciones" in a for a in _advertencias(p))


# ---------------------------------------------------------------------------
# Error 10 · pantallas que muestran algo que ningún endpoint entrega
# ---------------------------------------------------------------------------


def _gimnasio(endpoints: list[dict], componentes: list[str], acciones: list[dict]) -> Proyecto:
    """Un gimnasio: la administradora ve los instructores y cambia la tarifa (otro rubro que la lavandería)."""
    p = proyecto_en(Etapa.FRONTEND)
    p.etapas[Etapa.PRODUCTO].artefacto = ARTEFACTOS[Etapa.PRODUCTO].model_validate({
        **BASE[Etapa.PRODUCTO],
        "usuarios": [{"id": "U-01", "nombre": "Socio"}, {"id": "U-02", "nombre": "Instructor"},
                     {"id": "U-03", "nombre": "Administradora"}],
    }).model_dump(mode="json")
    p.etapas[Etapa.DATOS].artefacto = ARTEFACTOS[Etapa.DATOS].model_validate({
        "entidades": [_tabla("usuarios"), _tabla("clases"), _tabla("tarifas")],
    }).model_dump(mode="json")
    p.etapas[Etapa.API].artefacto = ARTEFACTOS[Etapa.API].model_validate({"endpoints": endpoints}).model_dump(mode="json")
    p.guardar_artefacto(Etapa.FRONTEND, ARTEFACTOS[Etapa.FRONTEND].model_validate({"pantallas": [{
        "id": "PANT-04", "nombre": "Administración", "proposito": "Gestionar el gimnasio.",
        "componentes": componentes, "acciones": acciones,
    }]}).model_dump(mode="json"), "base")
    return p


def _errores(p: Proyecto, etapa: Etapa = Etapa.FRONTEND) -> list[str]:
    from ideator.orquestador.consistencia import verificar_etapa

    return [x.descripcion for x in verificar_etapa(p, etapa) if x.severidad == "error"]


SOLO_ESCRITURA = [
    _endpoint(1, "POST", "/usuarios/instructores"),
    _endpoint(2, "PATCH", "/usuarios/instructores/{id}"),
    _endpoint(3, "PATCH", "/tarifas/{id}"),
    _endpoint(4, "GET", "/clases"),
]
COMPONENTES = ["Tabla de instructores con su estado", "Tarifa vigente", "Botón: Cambiar tarifa"]
ACCIONES = [{"etiqueta": "Guardar tarifa", "endpoint": "EP-03"}, {"etiqueta": "Desactivar", "endpoint": "EP-02"}]


def test_e10_una_lista_sin_get_que_la_entregue_es_error():
    """PANT-07 de la corrida: «Lista de empleados» sin ningún GET de empleados. Los instructores se guardan en la
    tabla de usuarios, como pasa casi siempre."""
    errores = _errores(_gimnasio(SOLO_ESCRITURA, COMPONENTES, ACCIONES))
    assert any("PANT-04" in e and "instructores" in e and "lista" in e for e in errores), errores


def test_e10_cambiar_un_valor_que_nadie_puede_leer_es_error():
    """El «precio actual» de la corrida: se cambiaba con PATCH, pero ningún GET lo entregaba."""
    errores = _errores(_gimnasio(SOLO_ESCRITURA, COMPONENTES, ACCIONES))
    assert any("EP-03" in e and "valor actual" in e for e in errores), errores


def test_e10_con_los_get_que_hacen_falta_no_hay_error():
    completos = SOLO_ESCRITURA + [_endpoint(5, "GET", "/usuarios/instructores"), _endpoint(6, "GET", "/tarifas")]
    assert not [e for e in _errores(_gimnasio(completos, COMPONENTES, ACCIONES)) if "GET" in e]


def test_e10_un_get_de_uno_solo_no_basta_para_una_lista():
    con_uno = SOLO_ESCRITURA + [_endpoint(5, "GET", "/usuarios/me"), _endpoint(6, "GET", "/tarifas/{id}")]
    errores = _errores(_gimnasio(con_uno, COMPONENTES, ACCIONES))
    assert any("instructores" in e for e in errores)
    assert not any("EP-03" in e for e in errores)  # para leer la tarifa actual, un GET de una basta


def test_e10_cambiar_sin_mostrar_es_solo_advertencia():
    """Cambiar la contraseña no exige leerla: si la pantalla no dice que muestra el valor, no bloquea."""
    from ideator.orquestador.consistencia import verificar_etapa

    p = _gimnasio([_endpoint(1, "PATCH", "/usuarios/me/clave")], ["Campo: clave nueva"],
                  [{"etiqueta": "Guardar", "endpoint": "EP-01"}])
    todos = verificar_etapa(p, Etapa.FRONTEND)
    assert not [x for x in todos if x.severidad == "error" and "EP-01" in x.descripcion]
    assert [x for x in todos if x.severidad == "advertencia" and "EP-01" in x.descripcion and "GET" in x.descripcion]


def test_e10_la_api_avisa_antes_de_llegar_a_las_pantallas():
    from ideator.orquestador.consistencia import verificar_etapa

    p = _gimnasio(SOLO_ESCRITURA, COMPONENTES, ACCIONES)
    avisos = [x.descripcion for x in verificar_etapa(p, Etapa.API) if x.severidad == "advertencia"]
    assert any("EP-03" in a and "GET" in a for a in avisos)
    assert not any("EP-04" in a and "ningún endpoint GET" in a for a in avisos)


# ---------------------------------------------------------------------------
# Error 11 · pruebas cuyo «Entonces» contradice la regla
# ---------------------------------------------------------------------------


def _caso(**datos):
    from ideator.esquemas.artefactos import CasoPrueba

    base = {"id": "PR-05", "nombre": "Cupo de la clase", "tipo": "funcional", "clase": "borde", "origen": "RN-01",
            "cita": "Cada clase admite como capacidad máxima 12 alumnas.", "componente": "EP-04"}
    return CasoPrueba.model_validate({**base, **datos})


def _hallazgos_caso(caso) -> list[str]:
    from ideator.orquestador.coherencia import problemas_calculo

    return [t for _s, t in problemas_calculo(caso)]


def test_e11_la_cuenta_acepta_y_el_entonces_rechaza():
    """PR-03-H de la corrida: «7 + 1 = 8; 8 ≤ 8 → se acepta» y «Entonces: HTTP 409»."""
    caso = _caso(dado="La clase ya tiene 11 reservas.", cuando="Una alumna reserva.",
                 calculo="11 + 1 = 12; 12 ≤ 12 → se acepta", entonces="HTTP 409. La clase está llena; no se crea la reserva.")
    assert any("contradice la regla" in h for h in _hallazgos_caso(caso))


def test_e11_con_un_maximo_incluido_el_valor_decide_aunque_la_cuenta_no_diga_nada():
    caso = _caso(dado="La clase ya tiene 11 reservas.", cuando="Una alumna reserva.",
                 calculo="11 + 1 = 12; 12 ≤ 12", entonces="HTTP 409, la clase está llena.")
    assert any("tiene que aceptarse" in h for h in _hallazgos_caso(caso))
    bien = _caso(dado="La clase ya tiene 12 reservas.", cuando="Una alumna reserva.",
                 calculo="12 + 1 = 13; 13 > 12", entonces="HTTP 409, la clase está llena.")
    assert not _hallazgos_caso(bien)


def test_e11_la_cuenta_usa_fechas_que_no_estan_en_el_dado():
    """PR-03-G: el «Dado» hablaba de mayo de 2024 y la cuenta de diciembre de 2026."""
    caso = _caso(cita="No se reserva con más de 14 días de anticipación.",
                 dado="Hoy es 2024-05-15. Reserva para el 2024-05-29.", cuando="La alumna confirma.",
                 calculo="2026-12-15 − 2026-12-01 = 14 días; 14 ≤ 14 → se acepta", entonces="HTTP 201, la reserva se crea.")
    assert any("2026-12-15" in h and "Dado" in h for h in _hallazgos_caso(caso))


def test_e11_borde_exacto_con_datos_que_no_estan_en_el_borde():
    caso = _caso(cita="No se reserva con más de 14 días de anticipación.",
                 dado="Hoy es 2024-05-15. Reserva para el 2024-05-30 (15 días, justo en el límite).",
                 cuando="La alumna confirma.", calculo="2024-05-30 − 2024-05-15 = 15 días; 15 > 14 → se rechaza",
                 entonces="HTTP 422, no se crea.")
    assert any("borde exacto" in h and "15 días" in h for h in _hallazgos_caso(caso))


def test_e11_una_prueba_bien_hecha_no_da_avisos():
    caso = _caso(cita="No se reserva con más de 14 días de anticipación.",
                 dado="Hoy es 2024-05-15. Reserva para el 2024-05-29 (justo en el límite).", cuando="La alumna confirma.",
                 calculo="2024-05-29 − 2024-05-15 = 14 días; 14 ≤ 14 → se acepta", entonces="HTTP 201, la reserva se crea.")
    assert not _hallazgos_caso(caso)


def test_e11_una_regla_de_capacidad_sin_unidad_conocida_tambien_exige_el_calculo():
    """«Capacidad máxima por franja es de 8 retiros»: ni «retiros» era unidad ni había «máximo de», y la prueba del
    borde pasaba sin cuenta."""
    from ideator.orquestador.coherencia import umbrales

    assert umbrales("Capacidad máxima por franja horaria es de 8 retiros.") == ["8"]
    caso = _caso(cita="Capacidad máxima por franja horaria es de 8 retiros.", dado="Hay 7 retiros.",
                 cuando="Se pide uno más.", entonces="Se acepta.")
    assert any("no trae el cálculo" in h for h in _hallazgos_caso(caso))


# ---------------------------------------------------------------------------
# Error 12 · preguntas que repiten lo ya respondido, y la contradicción que era una corrección
# ---------------------------------------------------------------------------

HISTORIAL = "¿La profesora debe poder ver el historial de asistencia de cada alumna (fecha y clase) en su panel?"


def _con_respondida(etapa: Etapa, texto: str, respuesta: str, en: Etapa) -> Proyecto:
    p = proyecto_en(etapa)
    q = p.agregar_pregunta(etapa=en, texto=texto)
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, respuesta
    return p


def test_e12_una_pregunta_de_otra_etapa_con_otras_palabras_trae_la_respuesta_anterior():
    """P-019 de la corrida (Arquitectura) repetía P-015 (Frontend) con otras palabras."""
    p = _con_respondida(Etapa.ARQUITECTURA, HISTORIAL, "No, basta con la asistencia de hoy.", Etapa.FRONTEND)
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Tengo una duda.", "preguntas_nuevas": [{
        "texto": "¿La recepcionista debe poder ver el historial completo de asistencia de cada alumna (fecha y clase)?", "bloqueante": False,
    }]})
    r = Orquestador(p, falso).turno("Sigamos.")
    nueva = r.preguntas_nuevas[0]
    previa = p.preguntas[0].id
    assert nueva.opciones[0] == f"Igual que en {previa}"
    assert "basta con la asistencia de hoy" in (nueva.sugerencia or "")


def test_e12_una_pregunta_de_otro_tema_no_trae_aviso():
    p = _con_respondida(Etapa.ARQUITECTURA, HISTORIAL, "No, basta con la asistencia de hoy.", Etapa.FRONTEND)
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Tengo una duda.", "preguntas_nuevas": [{
        "texto": "¿Los respaldos de la base de datos se guardan cada noche o cada semana?", "bloqueante": False,
    }]})
    nueva = Orquestador(p, falso).turno("Sigamos.").preguntas_nuevas[0]
    assert not any(o.startswith("Igual que en") for o in nueva.opciones)


def test_e12_igual_que_en_guarda_la_respuesta_anterior_escrita():
    p = _con_respondida(Etapa.ARQUITECTURA, HISTORIAL, "No, basta con la asistencia de hoy.", Etapa.FRONTEND)
    abierta = p.agregar_pregunta(etapa=Etapa.ARQUITECTURA, texto="¿La recepcionista ve el historial de asistencia?",
                                 opciones=[f"Igual que en {p.preguntas[0].id}"])
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Anotado.", "preguntas_resueltas": [abierta.id]})
    Orquestador(p, falso).responder(abierta.id, f"Igual que en {p.preguntas[0].id}")
    assert abierta.respuesta == f"Igual que en {p.preguntas[0].id}: No, basta con la asistencia de hoy."


CHOQUE = {
    "descripcion": "El artefacto decía 'El sistema asigna la herramienta disponible más cercana' y ahora el usuario dice que el vecino elige.",
    "antes": "recorrido_principal: ['El sistema asigna la herramienta disponible más cercana']",
    "ahora": "el vecino elige la herramienta que quiere",
    "severidad": "error",
}


def test_e12_la_correccion_que_el_cliente_acaba_de_pedir_no_es_una_contradiccion():
    """P-014 de la corrida: bloqueante, justo después de que la clienta pidió esa misma corrección."""
    p = proyecto_herramientas()
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Entendido.", "contradicciones": [CHOQUE]})
    r = Orquestador(p, falso).turno("Corrige el recorrido: el sistema no asigna nada, el vecino elige la herramienta que quiere.")
    assert not r.contradicciones
    assert any(e.accion == "contradiccion_descartada" and "pidió en este mensaje" in e.detalle for e in p.auditoria)


def test_e12_si_lo_anterior_tambien_lo_dijo_el_cliente_se_sigue_preguntando():
    p = proyecto_herramientas()
    q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quién elige la herramienta?")
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "El sistema asigna la herramienta disponible más cercana."
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Ojo.", "contradicciones": [CHOQUE]})
    r = Orquestador(p, falso).turno("Ahora quiero que el vecino elige la herramienta que quiere.")
    assert len(r.contradicciones) == 1


def test_e12_la_contradiccion_se_muestra_sin_jerga():
    from ideator.esquemas.respuestas import ContradiccionDetectada
    from ideator.orquestador import contradicciones

    c = ContradiccionDetectada.model_validate(CHOQUE)
    textos = " ".join([contradicciones.legible(c.descripcion), contradicciones.detalle(c), *contradicciones.opciones(c)])
    assert "artefacto" not in textos.lower()
    assert "recorrido_principal" not in textos and "['" not in textos
    assert "Recorrido principal: «El sistema asigna la herramienta disponible más cercana»" in textos
    assert contradicciones.legible(c.descripcion).startswith("Lo definido decía")


# ---------------------------------------------------------------------------
# Error 13 · preguntas sin orientación
# ---------------------------------------------------------------------------

YOGA = {
    "nombre_producto": "Reservas Yoga",
    "problema": "Las alumnas reservan por mensaje y se pierden cupos.",
    "usuarios": [{"id": "U-01", "nombre": "Alumna"}],
    "contexto": "Un estudio de yoga de barrio.",
}


def test_e13_la_pregunta_de_respaldo_tambien_trae_orientacion():
    """P-004, P-010, P-011 y P-012 de la corrida: «¿Me cuentas…?» sin orientación. La consulta corta respondió sin
    pregunta, así que salió la de respaldo, y nadie le pedía su orientación."""
    p = Proyecto.nuevo("Yoga", "Reservas para un estudio de yoga.")
    p.guardar_artefacto(Etapa.PRODUCTO, dict(YOGA), "base")
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Anotado."})
    falso.agregar_cobertura({"pregunta": None})
    r = Orquestador(p, falso, max_reintentos=1).turno("Eso es lo principal.")
    [nueva] = r.preguntas_nuevas
    assert nueva.texto.startswith("¿Me cuentas")
    # Segunda consulta: solo la orientación de la de respaldo.
    assert len(falso.llamadas_cobertura) == 2
    assert f'"sin_orientacion":[{{"id":"{nueva.id}"' in falso.llamadas_cobertura[-1]["mensajes"][-1]["content"]


def test_e13_la_orientacion_que_escribe_la_ia_queda_en_la_pregunta():
    p = Proyecto.nuevo("Yoga", "Reservas para un estudio de yoga.")
    p.guardar_artefacto(Etapa.PRODUCTO, dict(YOGA), "base")
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Anotado."})
    siguiente = "P-001"
    falso.agregar_cobertura({"pregunta": None}, {"orientaciones": [
        {"id": siguiente, "orientacion": "Lo habitual es partir con lo mínimo para probar la idea."}]})
    [nueva] = Orquestador(p, falso, max_reintentos=1).turno("Eso es lo principal.").preguntas_nuevas
    assert nueva.id == siguiente
    assert nueva.sugerencia == "Lo habitual es partir con lo mínimo para probar la idea."


def test_e13_una_pregunta_de_frontend_sin_orientacion_la_pide():
    """Las preguntas del Constructor en Frontend salían sin orientación: la consulta solo corría en Producto."""
    p = proyecto_en(Etapa.FRONTEND)
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Una duda.", "preguntas_nuevas": [
        {"texto": "¿La lista de reservas se ordena por hora o por nombre?", "bloqueante": False}]})
    falso.agregar_cobertura({"orientaciones": [{"id": "P-001", "orientacion": "Lo habitual es ordenar por hora."}]})
    [nueva] = Orquestador(p, falso, max_reintentos=1).turno("Sigamos.").preguntas_nuevas
    assert nueva.sugerencia == "Lo habitual es ordenar por hora."


def test_e13_no_se_pide_la_orientacion_para_siempre():
    p = proyecto_en(Etapa.FRONTEND)
    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Una duda.", "preguntas_nuevas": [
        {"texto": "¿La lista de reservas se ordena por hora o por nombre?", "bloqueante": False}]})
    orq = Orquestador(p, falso, max_reintentos=1)
    for _ in range(4):
        falso.agregar({"mensaje": "Sigo."})
        orq.turno("Sigamos.")
    assert len(falso.llamadas_cobertura) == 2  # dos intentos por pregunta y no más


def test_e13_el_ejemplo_del_prompt_ya_no_sugiere_que_sin_cuenta_no_hay_login():
    """P-001 traía el motivo «si solo son clientes, no hay login»: el prompt tenía de ejemplo «En apps sin cuenta lo
    habitual es no pedir login», y Qwen lo copiaba."""
    from ideator.prompts import textos

    todo = " ".join(str(v) for v in vars(textos).values() if isinstance(v, str))
    assert "no pedir login" not in todo
    assert "sin adelantar consecuencias que dependen de" in todo


# ---------------------------------------------------------------------------
# Error 15 · «Editar a mano»: la cardinalidad «N:1» y el 422 en palabras del cliente
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("escrita, esperada", [
    # «inscripciones N:1 clases»: muchas inscripciones por clase → clases 1:N inscripciones.
    ("N:1", ("clases", "inscripciones", "1:N")),
    ("n:1", ("clases", "inscripciones", "1:N")),
    ("muchos a uno", ("clases", "inscripciones", "1:N")),
    ("1:n", ("inscripciones", "clases", "1:N")),
    ("1-N", ("inscripciones", "clases", "1:N")),
    ("M:N", ("inscripciones", "clases", "N:M")),
])
def test_e15_la_cardinalidad_al_reves_se_da_vuelta(escrita, esperada):
    from ideator.esquemas.artefactos import Relacion

    r = Relacion.model_validate({"origen": "inscripciones", "destino": "clases", "cardinalidad": escrita})
    assert (r.origen, r.destino, r.cardinalidad) == esperada


def test_e15_el_error_de_validacion_se_explica_en_palabras_del_cliente():
    from pydantic import ValidationError

    from ideator.orquestador.aplicar import explicar_error_validacion

    datos = {"entidades": [], "relaciones": [{"origen": "clases", "destino": "alumnas", "cardinalidad": "varios"}],
             "motor": ["no", "es", "texto"]}
    with pytest.raises(ValidationError) as error:
        ARTEFACTOS[Etapa.DATOS].model_validate(datos)
    textos = explicar_error_validacion(error.value, datos)
    assert "Relaciones › clases → alumnas › Cardinalidad: «varios» no es un valor permitido; usa uno de estos: 1:1, 1:N, N:M." in textos
    assert any(t.startswith("Motor:") and "tiene que ser un texto" in t for t in textos)
    assert not any("Input should" in t for t in textos)
