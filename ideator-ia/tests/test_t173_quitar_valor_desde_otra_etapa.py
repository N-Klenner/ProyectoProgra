"""T173 (ensayo 4 Salud Familiar, 5-dic): desde la API se pidió «En Datos, quita 'vigente' de los valores permitidos
de examen.estado». La IA lo cambió, pero se descartó con «solo se modifica la etapa actual» (T155 reconocía «modelo
de datos», «base de datos» o «tabla», no «Datos» ni «examen.estado»), y el chat igual dijo «Ahora quedan…». Ahora
«En Datos» y «entidad.columna» nombran la etapa Datos, y quitar un valor permitido lo hace ThinkIT solo."""
from __future__ import annotations

import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import EstadoEtapa, Etapa
from ideator.orquestador import Orquestador, vacios
from ideator.orquestador.orquestador import _nombra_columna
from ideator.proveedores import ProveedorFalso

from tests.test_t173_valor_de_otro_objeto import _estado_examen, en_api

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0512_api.json").read_text(encoding="utf-8"))


def _con_vigente(p):
    vacios.agregar_valor_permitido(p.etapas[Etapa.DATOS].artefacto, "examen", "estado", "vigente")
    assert "'vigente'" in _estado_examen(p)[0]
    return p


def test_quitar_valor_permitido():
    datos = json.loads(json.dumps(DATOS["datos"]))
    vacios.agregar_valor_permitido(datos, "examen", "estado", "vigente")
    assert vacios.quitar_valor_permitido(datos, "examen", "estado", "vigente")
    examen = [e for e in datos["entidades"] if e["nombre"] == "examen"][0]
    desc = [a["descripcion"] for a in examen["atributos"] if a["nombre"] == "estado"][0]
    assert desc == "'pendiente_revision', 'confirmado' o 'archivado'."
    assert "CHECK (estado IN ('pendiente_revision', 'confirmado', 'archivado'))" in examen["restricciones"]


def test_pedirlo_desde_la_api_lo_quita_y_no_lo_vuelve_a_agregar():
    p = _con_vigente(en_api())
    falso = ProveedorFalso([{"mensaje": "Ahora quedan tres valores.", "cambios": []}])
    Orquestador(p, falso).turno("En Datos, quita 'vigente' de los valores permitidos de examen.estado: no es un estado del examen.")
    assert "'vigente'" not in _estado_examen(p)[0]
    assert not any("'vigente'" in r for r in _estado_examen(p)[1])
    assert p.etapas[Etapa.DATOS].estado == EstadoEtapa.APROBADA


def test_con_la_tabla_y_la_columna_tambien():
    p = _con_vigente(en_api())
    Orquestador(p, ProveedorFalso([{"mensaje": "Ok.", "cambios": []}])).turno(
        "En el modelo de datos, en la tabla examen, quita 'vigente' de los valores de estado.")
    assert "'vigente'" not in _estado_examen(p)[0]


def test_en_datos_y_entidad_columna_nombran_la_etapa():
    p = en_api()
    orq = Orquestador(p, ProveedorFalso([]))
    orq._texto_propio = None
    assert orq._etapa_anterior_nombrada(Etapa.API, "datos", "En Datos, cambia la descripción de perfil.comuna") == Etapa.DATOS
    assert orq._etapa_anterior_nombrada(Etapa.API, "datos", "Cambia examen.estado") == Etapa.DATOS
    assert orq._etapa_anterior_nombrada(Etapa.API, "datos", "Cambia la respuesta de EP-42") is None
    assert _nombra_columna("quita 'x' de examen.estado", p.etapas[Etapa.DATOS].artefacto)
    assert not _nombra_columna("ver resumen.pdf", p.etapas[Etapa.DATOS].artefacto)
