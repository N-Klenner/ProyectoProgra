"""T155 (ensayo Salud Familiar, 4-dic-2026).

1. En Frontend el usuario pidió «agrega al titular en EP-16»: la IA lo hizo en la API y se descartó con «solo se
   modifica la etapa actual». Ahora un cambio a una etapa ANTERIOR y aprobada se aplica si el usuario nombró el
   elemento (su ID) o la etapa.
2. En P-024 el usuario eligió «El titular también lo ve» y ThinkIT abrió una contradicción bloqueante sobre esa
   misma respuesta. Ahora queda resuelta con «Vale lo nuevo» (lo que el usuario acaba de responder).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, EstadoPregunta, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))
TITULAR = ["Cuidador administrador", "Cuidador colaborador", "Titular"]


def en_frontend() -> Proyecto:
    p = Proyecto.nuevo("Salud Familiar", DATOS["idea"])
    for etapa in ORDEN_ETAPAS[:ORDEN_ETAPAS.index(Etapa.FRONTEND) + 1]:
        p.guardar_artefacto(etapa, ARTEFACTOS[etapa].model_validate(DATOS[etapa.value]).model_dump(mode="json"), "fixture")
        p.etapas[etapa].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.FRONTEND].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.FRONTEND
    return p


def _ep16(p: Proyecto) -> dict:
    return next(e for e in p.etapas[Etapa.API].artefacto["endpoints"] if e["id"] == "EP-16")


def _cambio_ep16(p: Proyecto, etapa: str = "api") -> dict:
    nuevo = copy.deepcopy(_ep16(p))
    nuevo["roles"] = TITULAR
    return {"etapa": etapa, "campo": "endpoints+", "respaldo": "", "valor": [nuevo]}


def test_nombrar_el_endpoint_permite_corregir_la_api_desde_frontend():
    p = en_frontend()
    total = len(p.etapas[Etapa.API].artefacto["endpoints"])
    falso = ProveedorFalso([{"mensaje": "Actualicé EP-16.", "cambios": [_cambio_ep16(p)]}])
    r = Orquestador(p, falso).turno("Agrega al titular en EP-16, también ve sus exámenes.")
    assert _ep16(p)["roles"] == TITULAR, r.campos_descartados
    assert len(p.etapas[Etapa.API].artefacto["endpoints"]) == total
    assert "api.endpoints+" in r.campos_cambiados or any(c.startswith("api.") for c in r.campos_cambiados)
    assert p.etapas[Etapa.API].estado == EstadoEtapa.APROBADA


def test_nombrar_la_etapa_tambien_sirve():
    p = en_frontend()
    falso = ProveedorFalso([{"mensaje": "Listo.", "cambios": [_cambio_ep16(p, "Backend y API")]}])
    Orquestador(p, falso).turno("En la API, el historial de exámenes también lo ve el titular.")
    assert _ep16(p)["roles"] == TITULAR


def test_sin_nombrar_nada_de_esa_etapa_se_descarta():
    p = en_frontend()
    antes = _ep16(p)["roles"]
    falso = ProveedorFalso([{"mensaje": "Listo.", "cambios": [_cambio_ep16(p)]}])
    r = Orquestador(p, falso).turno("Que la pantalla de historial tenga filtro por fecha.")
    assert _ep16(p)["roles"] == antes
    assert any("solo se modifica la etapa actual" in d for d in r.campos_descartados)


def test_una_etapa_posterior_sigue_sin_poder_modificarse():
    p = en_frontend()
    falso = ProveedorFalso([{"mensaje": "Listo.", "cambios": [
        {"etapa": "arquitectura", "campo": "estilo", "valor": "monolito"}]}])
    r = Orquestador(p, falso).turno("En arquitectura usa un monolito.")
    assert any("solo se modifica la etapa actual" in d for d in r.campos_descartados)


def test_contradiccion_sobre_la_respuesta_recien_dada_queda_resuelta():
    p = en_frontend()
    p.preguntas.append(Pregunta(
        id="P-024", etapa=Etapa.FRONTEND, texto="¿El titular ve su historial de exámenes en PANT-10?",
        opciones=["Solo los cuidadores", "El titular también lo ve"], origen="ia",
    ))
    falso = ProveedorFalso([{"mensaje": "Registrado.", "cambios": [], "contradicciones": [{
        "descripcion": "PANT-10 mostraría el historial al titular, pero EP-16 no lo permite.",
        "antes": "Lo ven el cuidador administrador y el cuidador colaborador",
        "ahora": "El titular también lo ve",
        "severidad": "error",
    }]}])
    Orquestador(p, falso).responder("P-024", "El titular también lo ve")
    contra = [q for q in p.preguntas if q.origen == "contradiccion"]
    assert contra and contra[0].estado == EstadoPregunta.RESPONDIDA
    assert contra[0].respuesta.startswith("Vale lo nuevo")
    assert not [q for q in p.preguntas if q.estado == EstadoPregunta.ABIERTA and q.bloqueante]


def test_contradiccion_con_algo_que_dijo_el_usuario_antes_se_sigue_preguntando():
    p = en_frontend()
    p.preguntas.append(Pregunta(
        id="P-024", etapa=Etapa.FRONTEND, texto="¿El titular ve su historial?", opciones=["Sí", "No"], origen="ia",
    ))
    falso = ProveedorFalso([{"mensaje": "Registrado.", "cambios": [], "contradicciones": [{
        "descripcion": "Choca con lo que dijiste en la idea.",
        "antes": DATOS["idea"][:120],
        "ahora": "El titular también lo ve",
        "severidad": "error",
    }]}])
    Orquestador(p, falso).responder("P-024", "El titular también lo ve")
    contra = [q for q in p.preguntas if q.origen == "contradiccion"]
    assert contra and contra[0].estado == EstadoPregunta.ABIERTA
