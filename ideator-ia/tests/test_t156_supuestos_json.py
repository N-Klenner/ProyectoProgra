"""T156: «supuestos_nuevos» que llega como JSON dentro de un texto (Salud Familiar, 4-dic, S-010)."""
from pathlib import Path

from ideator.esquemas.artefactos import ArtefactoDatos
from ideator.esquemas.respuestas import RespuestaTurno, crear_modelo_propuesta

S010 = (Path(__file__).parent / "datos" / "salud_familiar_0412_s010.txt").read_text(encoding="utf-8")


def test_el_texto_real_de_s010_se_separa_en_supuestos_y_preguntas():
    r = RespuestaTurno.model_validate({"mensaje": "x", "supuestos_nuevos": [S010]})
    assert len(r.supuestos_nuevos) == 18
    assert r.supuestos_nuevos[0].startswith("Identificadores BIGINT")
    assert not any(s.lstrip().startswith(("[", "{", '"')) for s in r.supuestos_nuevos)
    assert [p.texto[:30] for p in r.preguntas_nuevas] == [
        "¿Quieres guardar los cambios a", "¿El resumen médico generado de"]


def test_en_la_propuesta_de_datos_tambien():
    modelo = crear_modelo_propuesta(ArtefactoDatos)
    r = modelo.model_validate({"mensaje": "x", "artefacto": {}, "supuestos_nuevos": S010})
    assert len(r.supuestos_nuevos) == 18 and len(r.preguntas_nuevas) == 2


def test_supuestos_normales_no_cambian():
    r = RespuestaTurno.model_validate({"mensaje": "x", "supuestos_nuevos": ["[Nota] se usa UTC", "Otro"]})
    assert r.supuestos_nuevos == ["[Nota] se usa UTC", "Otro"]


def test_codigos_de_pregunta_no_son_requisitos_de_un_endpoint():
    from ideator.esquemas.artefactos import Endpoint
    ep = Endpoint(id="EP-11", metodo="POST", ruta="/invitaciones", descripcion="x", requisitos=["RF-01", "P-015", " p-005 "])
    assert ep.requisitos == ["RF-01"]


def test_variantes_de_una_misma_causa_no_generan_advertencia():
    import json
    from ideator.esquemas.artefactos import ArtefactoApi
    from ideator.orquestador import vacios
    datos = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))
    avisos = vacios.respuestas_sin_codigo(ArtefactoApi.model_validate(datos["api"]))
    assert not any("no habla de «esta vencida»" in a[1] or "no habla de «un campo" in a[1] for a in avisos)
    assert len(avisos) <= 3


def test_dos_causas_distintas_siguen_avisandose():
    from ideator.esquemas.artefactos import ArtefactoApi
    from ideator.orquestador import vacios
    api = ArtefactoApi.model_validate({"endpoints": [{
        "id": "EP-01", "metodo": "POST", "ruta": "/socios", "descripcion": "x",
        "respuestas": [{"codigo": 409, "cuando": "Ya existe una cuenta con ese email o con ese número de socio",
                        "codigo_error": "EMAIL_EN_USO"}] * 1}]})
    assert vacios.respuestas_sin_codigo(api)


def test_campo_inventado_de_supuestos_va_a_supuestos():
    r = RespuestaTurno.model_validate({"mensaje": "x", "cambios": [
        {"campo": "supuestos_nuevos_marcador", "valor": ["Se usa la hora de Chile"]}]})
    assert r.cambios == [] and r.supuestos_nuevos == ["Se usa la hora de Chile"]
