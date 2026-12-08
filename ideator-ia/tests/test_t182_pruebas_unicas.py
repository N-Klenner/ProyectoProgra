"""T182: pruebas de integración, una sola hora base y una sola base de datos de ejemplo, IDs que no cambian de
significado al volver a proponer, y quitar pruebas por ID.

Evaluación del caso Salud Familiar (7-dic): 199 unitarias, 285 funcionales y 0 de integración; dos horas base
(2026-05-20 y 2026-12-03); al regenerar, PR-01 pasó de «edad 18 años» a «rectificación»; y la IA dijo que para quitar
PR-27 había que reenviar la lista completa.
"""

from __future__ import annotations

import copy

from conftest import PRUEBAS, completar_hasta
from ideator.esquemas.artefactos import CasoPrueba
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.exportar import renderizar
from ideator.orquestador import Orquestador, vigencia
from ideator.orquestador.compuertas import TEXTO_SIN_HORA_BASE, TEXTO_SIN_INTEGRACION, pendientes
from ideator.orquestador.ids_pruebas import asignar_ids
from ideator.prompts.textos import REGLAS_PRUEBAS
from ideator.proveedores import ProveedorFalso


def en_pruebas() -> Proyecto:
    return completar_hasta(Proyecto.nuevo("Farmacias", "Comparar farmacias"), Etapa.FRONTEND)


def con_pruebas() -> Proyecto:
    return completar_hasta(Proyecto.nuevo("Farmacias", "Comparar farmacias"), Etapa.PRUEBAS)


# --- Tipo integración ------------------------------------------------------------------------------------------


def test_el_tipo_integracion_se_acepta_con_o_sin_tilde():
    base = {"id": "PR-1", "nombre": "x", "origen": "RF-01", "cita": "c", "dado": "d", "cuando": "c", "entonces": "e"}
    assert CasoPrueba.model_validate({**base, "tipo": "integración"}).tipo == "integracion"
    assert CasoPrueba.model_validate({**base, "tipo": "Integracion"}).tipo == "integracion"
    assert CasoPrueba.model_validate({**base, "tipo": "e2e"}).tipo == "funcional"


def test_sin_integracion_con_muchas_pruebas_es_pendiente():
    p = con_pruebas()
    casos = p.etapas[Etapa.PRUEBAS].artefacto["casos"]
    casos.extend(copy.deepcopy(casos[0]) | {"id": f"PR-{i}"} for i in range(20, 25))
    assert TEXTO_SIN_INTEGRACION in pendientes(p, Etapa.PRUEBAS)
    casos[2]["tipo"] = "integracion"
    assert TEXTO_SIN_INTEGRACION not in pendientes(p, Etapa.PRUEBAS)


def test_el_documento_cuenta_los_tres_tipos_y_explica_integracion():
    p = con_pruebas()
    p.etapas[Etapa.PRUEBAS].artefacto["casos"][3]["tipo"] = "integracion"
    doc = renderizar(p)["pruebas.md"]
    assert "3 unitarias, 1 de integración y 3 funcionales." in doc
    assert "| integración · " in doc  # T185: tabla
    assert "**integración** (dos partes reales que cooperan" in doc


def test_el_prompt_pide_integracion_y_quitar_con_casos_menos():
    assert '"casos-"' in REGLAS_PRUEBAS and "reenviar la lista" in REGLAS_PRUEBAS
    assert "Solo si el usuario pide quitar una, envía la lista completa" not in REGLAS_PRUEBAS
    assert '"integracion"' in REGLAS_PRUEBAS


# --- Hora base y semillas ---------------------------------------------------------------------------------------


def test_sin_hora_base_es_pendiente_y_con_ella_va_al_documento():
    p = con_pruebas()
    p.etapas[Etapa.PRUEBAS].artefacto["hora_base"] = None
    assert TEXTO_SIN_HORA_BASE in pendientes(p, Etapa.PRUEBAS)
    p.etapas[Etapa.PRUEBAS].artefacto["hora_base"] = "2026-12-03T09:00:00-03:00"
    assert TEXTO_SIN_HORA_BASE not in pendientes(p, Etapa.PRUEBAS)
    assert "**Hora base de todas las pruebas:** 2026-12-03T09:00:00-03:00" in renderizar(p)["pruebas.md"]


def test_otra_hora_base_en_un_supuesto_es_inconsistencia():
    p = con_pruebas()
    p.etapas[Etapa.PRUEBAS].artefacto["hora_base"] = "2026-12-03T09:00:00-03:00"
    s = p.agregar_supuesto(Etapa.PRUEBAS, "La hora simulada de las pruebas es 2026-05-20 10:00.")
    hallado = [h for h in vigencia.hallazgos(p) if "2026-05-20" in h.texto]
    assert hallado and s.id in hallado[0].texto and hallado[0].etapa == Etapa.PRUEBAS


def test_el_mismo_registro_con_otros_valores_es_inconsistencia():
    p = con_pruebas()
    p.etapas[Etapa.PRUEBAS].artefacto["datos_prueba"].append({
        "nombre": "cadenas_demo", "entidad": "cadena", "proposito": "Demo",
        "registros": '[{"id": 1, "nombre": "Cadena Oriente"}]',
    })
    assert any("registro 1 de «cadena»" in h.texto for h in vigencia.hallazgos(p))


# --- IDs estables ------------------------------------------------------------------------------------------------


def test_la_misma_prueba_conserva_su_id_y_las_nuevas_siguen_al_mayor():
    anteriores = [
        {"id": "PR-01", "origen": "RF-01", "cita": "Edad mínima 18 años", "clase": "borde", "nombre": "a"},
        {"id": "PR-02", "origen": "RF-02", "cita": "Rectificación", "clase": "normal", "nombre": "b"},
        {"id": "PR-07", "origen": "RF-03", "cita": "Otra", "clase": "normal", "nombre": "c"},
    ]
    nuevos = [
        {"id": "PR-01", "origen": "RF-02", "cita": "Rectificación", "clase": "normal", "nombre": "b2"},
        {"id": "PR-02", "origen": "RF-09", "cita": "Nueva", "clase": "normal", "nombre": "n"},
        {"id": "PR-03", "origen": "RF-01", "cita": "edad mínima 18 años", "clase": "borde", "nombre": "a2"},
    ]
    assert asignar_ids(anteriores, nuevos, set()) == ["PR-02", "PR-08", "PR-01"]


def test_volver_a_proponer_pruebas_no_renumera():
    p = con_pruebas()
    artefacto = copy.deepcopy(PRUEBAS)
    # La IA numera desde PR-01 y pone primero la prueba que antes era PR-05.
    casos = artefacto["casos"]
    casos.insert(0, casos.pop(4))
    for i, caso in enumerate(casos, start=1):
        caso["id"] = f"PR-{i:02d}"
    orq = Orquestador(p, ProveedorFalso([{"mensaje": "Propuesta.", "artefacto": artefacto}]))
    orq.reabrir(Etapa.PRUEBAS)
    orq.proponer()
    por_cita = {(c["origen"], c["cita"], c["nombre"]): c["id"] for c in p.etapas[Etapa.PRUEBAS].artefacto["casos"]}
    assert por_cita[("RN-01", "Solo sucursales con stock", "Stock cero no se muestra")] == "PR-05"
    assert sorted(por_cita.values()) == [f"PR-{i:02d}" for i in range(1, 8)]


def test_avisa_si_quedan_menos_pruebas_que_antes():
    p = con_pruebas()
    artefacto = copy.deepcopy(PRUEBAS)
    artefacto["casos"] = artefacto["casos"][:4]
    orq = Orquestador(p, ProveedorFalso([{"mensaje": "Propuesta.", "artefacto": artefacto}]))
    orq.reabrir(Etapa.PRUEBAS)
    r = orq.proponer()
    assert "antes había 7 pruebas y ahora hay 4" in r.mensaje


def test_quitar_una_prueba_con_casos_menos():
    p = en_pruebas()
    p.etapas[Etapa.PRUEBAS].artefacto = copy.deepcopy(PRUEBAS)
    falso = ProveedorFalso([{"mensaje": "Quité PR-02.", "cambios": [{"campo": "casos-", "valor": ["PR-02"]}]}])
    Orquestador(p, falso).turno("Quita la PR-02, sobra.")
    ids = [c["id"] for c in p.etapas[Etapa.PRUEBAS].artefacto["casos"]]
    assert "PR-02" not in ids and len(ids) == len(PRUEBAS["casos"]) - 1
