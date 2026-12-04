"""T153: un POST que no crea nada (cerrar sesión, procesos programados) no necesita cuerpo (Salud Familiar, 4-dic-2026).

EP-03, EP-37, EP-38 y EP-50 salían como 4 preguntas bloqueantes «EP-xx (POST) no documenta el cuerpo de la
solicitud» y, aunque el equipo respondiera «no lleva cuerpo», seguían bloqueando Generar.
"""

from __future__ import annotations

from ideator.esquemas.comunes import Etapa
from ideator.preparacion.preparacion import vacios_estructurales
from test_t151_pruebas_no_se_borran import proyecto_en_revision


def test_caso_real_sin_preguntas_de_cuerpo():
    p = proyecto_en_revision()
    assert not [t for t in map(str, vacios_estructurales(p)) if "no documenta el cuerpo" in t]


def _con_endpoint(ep: dict):
    p = proyecto_en_revision()
    art = p.etapas[Etapa.API].artefacto
    art["endpoints"] = [*art["endpoints"], ep]
    return p


def test_post_que_crea_sin_cuerpo_sigue_avisando():
    p = _con_endpoint({"id": "EP-99", "metodo": "POST", "ruta": "/api/v1/reservas", "descripcion": "Crea una reserva.",
                       "respuestas": [{"codigo": 201, "cuando": "Reserva creada."}]})
    assert [t for t in map(str, vacios_estructurales(p)) if "EP-99 (POST) no documenta el cuerpo" in t]


def test_post_que_crea_pero_dice_sin_cuerpo_no_avisa():
    p = _con_endpoint({"id": "EP-99", "metodo": "POST", "ruta": "/api/v1/copias", "descripcion": "Crea una copia del día. Sin cuerpo.",
                       "respuestas": [{"codigo": 201, "cuando": "Copia creada."}]})
    assert not [t for t in map(str, vacios_estructurales(p)) if "EP-99" in t]


def test_put_sin_cuerpo_sigue_avisando():
    p = _con_endpoint({"id": "EP-99", "metodo": "PUT", "ruta": "/api/v1/ajustes", "descripcion": "Cambia los ajustes.",
                       "respuestas": [{"codigo": 200, "cuando": "Guardado."}]})
    assert [t for t in map(str, vacios_estructurales(p)) if "EP-99 (PUT) no documenta el cuerpo" in t]


def test_t156_responder_no_lleva_cuerpo_quita_el_bloqueo():
    from ideator.esquemas.comunes import EstadoPregunta, Pregunta
    p = _con_endpoint({"id": "EP-99", "metodo": "POST", "ruta": "/api/v1/reservas", "descripcion": "Crea una reserva.",
                       "respuestas": [{"codigo": 201, "cuando": "Reserva creada."}]})
    p.preguntas.append(Pregunta(id="P-090", etapa=Etapa.REVISION, texto="EP-99 (POST) no documenta el cuerpo de la solicitud.",
                                origen="preparacion", estado=EstadoPregunta.RESPONDIDA,
                                respuesta="No lleva cuerpo: la acción se identifica por la ruta."))
    assert not [t for t in map(str, vacios_estructurales(p)) if "EP-99" in t]
