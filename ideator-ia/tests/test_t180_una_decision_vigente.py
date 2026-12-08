"""T180: en los documentos queda una sola decisión vigente.

Evaluación del caso Salud Familiar (7-dic, compañeros de Nico): 192 supuestos, algunos repetidos 3 o 4 veces y
contradiciendo al cuerpo («perfil ajeno responde 403» con los endpoints en 404, «Esta entrega cubre solo RF-03 y
RF-04, como se pidió»), y la sección 0 decía que la sección 15 (los supuestos) gana. La sección 16 copiaba frases
del chat. Aquí se prueba el ciclo de vida de los supuestos, la regla de prioridad invertida y la sección 16.
"""

from __future__ import annotations

from conftest import completar_hasta
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import RespuestaTurno
from ideator.exportar import contexto_plantillas, renderizar
from ideator.orquestador import Orquestador
from ideator.prompts.constructor import contexto_proyecto
from ideator.proveedores import ProveedorFalso


def nuevo() -> Proyecto:
    return Proyecto.nuevo("Salud", "Una app para la salud de la familia.")


def en_revision() -> Proyecto:
    return completar_hasta(Proyecto.nuevo("Taller", "Reservar hora en un taller."), Etapa.ARQUITECTURA)


# ---------------------------------------------------------------------------
# Ciclo de vida de los supuestos
# ---------------------------------------------------------------------------


def test_el_mismo_supuesto_no_se_agrega_dos_veces():
    p = nuevo()
    a = p.agregar_supuesto(Etapa.API, "Un perfil ajeno responde 404.")
    b = p.agregar_supuesto(Etapa.API, "un perfil ajeno responde 404")
    assert a is not None and b is None
    assert len(p.supuestos) == 1


def test_uno_casi_igual_reemplaza_al_anterior():
    p = nuevo()
    viejo = p.agregar_supuesto(Etapa.API, "La extracción de documentos no se registra como tarea programada del sistema.")
    nuevo_s = p.agregar_supuesto(Etapa.API, "La extracción de documentos se registra como tarea programada del sistema.")
    assert nuevo_s is not None
    assert viejo.vigente is False and viejo.reemplazado_por == nuevo_s.id
    assert [s.id for s in p.supuestos_vigentes()] == [nuevo_s.id]


def test_retirar_por_id_acepta_formas_cortas():
    p = nuevo()
    s = p.agregar_supuesto(Etapa.DATOS, "Precio como DECIMAL(10,3).")
    assert p.retirar_supuesto("s-1") is s and s.vigente is False
    assert p.retirar_supuesto("S-001") is None  # ya retirado
    assert p.retirar_supuesto("S-999") is None
    assert any(e.accion == "supuesto_retirado" for e in p.auditoria)


def test_la_ia_retira_un_supuesto_en_el_turno():
    p = nuevo()
    s = p.agregar_supuesto(Etapa.PRODUCTO, "Los perfiles no tienen zona horaria propia.")
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "Anoté que cada perfil guarda su zona horaria.",
        "supuestos_retirados": [s.id],
        "supuestos_nuevos": ["Cada perfil guarda su zona horaria; por defecto America/Santiago."],
    })
    r = Orquestador(p, falso).turno("Cada perfil tiene su zona horaria, por defecto America/Santiago.")
    assert r.supuestos_retirados == ["S-001"]
    assert s.vigente is False
    assert [x.texto for x in p.supuestos_vigentes()] == ["Cada perfil guarda su zona horaria; por defecto America/Santiago."]


def test_supuestos_retirados_tolera_texto_suelto():
    r = RespuestaTurno.model_validate({"mensaje": "ok", "supuestos_retirados": "S-003 y S-010"})
    assert r.supuestos_retirados == ["S-003", "S-010"]


def test_la_ia_solo_ve_los_vigentes_y_con_su_id():
    p = nuevo()
    viejo = p.agregar_supuesto(Etapa.PRODUCTO, "Un perfil ajeno responde 403.")
    p.agregar_supuesto(Etapa.PRODUCTO, "La sesión dura 12 horas.")
    p.retirar_supuesto(viejo.id)
    supuestos = contexto_proyecto(p, Etapa.PRODUCTO)["supuestos"]
    assert supuestos == ["S-002: La sesión dura 12 horas."]


def test_una_propuesta_completa_retira_los_supuestos_anteriores_de_la_etapa():
    p = completar_hasta(Proyecto.nuevo("Taller", "Reservar hora en un taller."), Etapa.PRODUCTO)
    viejo = p.agregar_supuesto(Etapa.DATOS, "La hora simulada de las pruebas es 2026-05-20 10:00.")
    otro = p.agregar_supuesto(Etapa.PRODUCTO, "La interfaz está en español.")
    from conftest import ARTEFACTOS

    falso = ProveedorFalso()
    falso.agregar({"mensaje": "Propuse el modelo.", "artefacto": ARTEFACTOS[Etapa.DATOS], "supuestos_nuevos": ["IDs BIGINT."]})
    Orquestador(p, falso).proponer()
    assert viejo.vigente is False
    assert otro.vigente is True  # solo los de la etapa que se volvió a proponer
    assert "IDs BIGINT." in [s.texto for s in p.supuestos_vigentes(Etapa.DATOS)]


# ---------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------


def test_los_retirados_y_los_que_hablan_del_chat_no_van_a_los_documentos():
    p = en_revision()
    retirado = p.agregar_supuesto(Etapa.API, "Un perfil al que no pertenece responde 403.")
    p.retirar_supuesto(retirado.id)
    p.agregar_supuesto(Etapa.API, "Esta entrega cubre solo RF-03 y RF-04, como se pidió.")
    p.agregar_supuesto(Etapa.API, "Paginación con pagina y por_pagina, máximo 100.")
    spec = renderizar(p)["especificacion-producto.md"]
    assert "responde 403" not in spec
    assert "Esta entrega cubre" not in spec
    assert "Paginación con pagina y por_pagina" in spec
    assert "manda esa respuesta" not in spec


def test_la_seccion_0_ya_no_dice_que_gana_la_seccion_15():
    spec = renderizar(en_revision())["especificacion-producto.md"]
    assert "gana la decisión de la sección 15" not in spec
    assert "Un supuesto nunca anula el cuerpo ni una decisión" in spec


def test_la_seccion_16_muestra_la_decision_y_no_la_conversacion():
    p = en_revision()
    q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Cuándo avisa la reposición?", opciones=["Menos de 5 días", "5 días o menos"])
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "yo no pedí eso, hoy dice menos de 5, pero es 5 o menos"
    q.decision = "El aviso de reposición sale cuando quedan 5 días o menos."
    spec = renderizar(p)["especificacion-producto.md"]
    assert "## 16. Decisiones del equipo" in spec
    assert f"**{q.id}** · El aviso de reposición sale cuando quedan 5 días o menos." in spec
    assert "yo no pedí eso" not in spec


def test_sin_decision_va_la_pregunta_y_la_respuesta():
    p = en_revision()
    q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Se cobra por reservar?")
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "No, es gratis."
    assert f"**{q.id}** · ¿Se cobra por reservar? → No, es gratis." in renderizar(p)["especificacion-producto.md"]


def test_una_contradiccion_resuelta_no_va_si_nadie_la_cita():
    p = en_revision()
    q = p.agregar_pregunta(etapa=Etapa.API, texto="Contradicción: 403 o 404 para un perfil ajeno", origen="contradiccion")
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "Vale lo nuevo (lo respondiste en P-003): 404 para recursos ajenos"
    ctx = contexto_plantillas(p)
    assert all(r["id"] != q.id for r in ctx["respuestas_equipo"])
    assert all("Contradicción" not in d["pregunta"] for d in ctx["decisiones_revision"])


def test_una_contradiccion_citada_va_sin_el_vale_lo_nuevo():
    p = en_revision()
    q = p.agregar_pregunta(etapa=Etapa.API, texto="Contradicción: 403 o 404 para un perfil ajeno", origen="contradiccion")
    q.estado, q.respuesta = EstadoPregunta.RESPONDIDA, "Vale lo nuevo (lo respondiste en P-003): 404 para recursos ajenos"
    api = p.etapas[Etapa.API].artefacto
    api["convenciones"]["otras"] = [f"Recursos ajenos responden 404 ({q.id})."]
    fila = next(r for r in contexto_plantillas(p)["respuestas_equipo"] if r["id"] == q.id)
    assert fila["respuesta"] == "404 para recursos ajenos"


def test_la_decision_que_escribe_la_ia_se_guarda_en_la_pregunta():
    p = nuevo()
    q = p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quién revoca un resumen?")
    falso = ProveedorFalso()
    falso.agregar({
        "mensaje": "Anotado.",
        "preguntas_resueltas": [q.id],
        "decisiones": [{"pregunta": q.id, "decision": "El titular y el administrador revocan cualquier resumen; el colaborador, solo los suyos."}],
    })
    Orquestador(p, falso).responder(q.id, "titular y admin cualquiera, colaborador solo los que creó")
    assert q.decision.startswith("El titular y el administrador revocan")
