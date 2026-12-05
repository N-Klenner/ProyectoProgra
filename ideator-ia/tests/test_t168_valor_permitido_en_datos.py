"""T168 (ensayo 3 Salud Familiar, 4-dic): EP-50 deja examen.estado en 'archivado', pero Datos solo permite 'borrador',
'confirmado' y 'lectura_fallida'. Al escribir «En Datos, agrega 'archivado' a los valores permitidos de examen.estado»
la IA contestó que había que reabrir Datos. Ahora ThinkIT lo agrega solo, porque el usuario lo pidió."""
from __future__ import annotations

import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS, ArtefactoApi
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, vacios
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412c_api.json").read_text(encoding="utf-8"))


def en_api() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:ORDEN_ETAPAS.index(Etapa.API) + 1]:
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.API].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.API
    return p


def _fuera(p):
    datos = ARTEFACTOS[Etapa.DATOS].model_validate(p.etapas[Etapa.DATOS].artefacto)
    return [(e, c, v) for _, e, c, v in vacios.valores_fuera(datos, ArtefactoApi.model_validate(p.etapas[Etapa.API].artefacto))]


def test_el_caso_del_ensayo_tiene_el_valor_fuera():
    assert ("examen", "estado", "archivado") in _fuera(en_api())


def test_pedirlo_en_el_chat_lo_agrega_a_datos():
    p = en_api()
    falso = ProveedorFalso([{"mensaje": "No lo pude aplicar desde esta etapa: reabre Datos.", "cambios": []}])
    Orquestador(p, falso).turno("En Datos, agrega 'archivado' a los valores permitidos de examen.estado.")
    assert ("examen", "estado", "archivado") not in _fuera(p)
    assert p.etapas[Etapa.DATOS].estado == EstadoEtapa.APROBADA


def test_sin_pedirlo_no_se_toca_datos():
    p = en_api()
    antes = json.dumps(p.etapas[Etapa.DATOS].artefacto, sort_keys=True)
    Orquestador(p, ProveedorFalso([{"mensaje": "Ok.", "cambios": []}])).turno("¿Cuántos endpoints hay?")
    assert json.dumps(p.etapas[Etapa.DATOS].artefacto, sort_keys=True) == antes


def test_el_aviso_dice_que_escribir():
    datos = ARTEFACTOS[Etapa.DATOS].model_validate(DATOS["datos"])
    textos = [t for _, t in vacios.valores_fuera_de_restriccion(datos, ArtefactoApi.model_validate(DATOS["api"]))]
    assert any("En Datos, agrega 'archivado' a examen.estado" in t for t in textos)
