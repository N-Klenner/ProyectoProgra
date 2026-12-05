"""T174 (ensayo 4 Salud Familiar, 5-dic): 4 pendientes falsos en Pruebas, uno de ellos bloqueó la Revisión.
- PR-53 «09:00 + 10 min = 09:10 (no 09:20)»: se leía como que la cuenta usaba 09:20.
- PR-110 clase permiso con «404 sin datos del perfil 1» (la convención responde 404 a quien no es miembro).
- PR-171 «El enlace ya no es vigente»: se leía como aceptar.
- RF-05 «Botón Posponer de 10 minutos»: se pedía una prueba «que se rechace al pasarlo por poco» y, al agregarla,
  «compara con el límite 10». Posponer 10 minutos es lo que corre la toma, no un límite."""
from __future__ import annotations

from ideator.esquemas.artefactos import CasoPrueba
from ideator.orquestador import coherencia, origen


def _caso(**kw):
    base = {"id": "PR-01", "nombre": "x", "clase": "borde", "origen": "RF-05", "cita": "", "dado": "", "cuando": "", "entonces": ""}
    base.update(kw)
    return CasoPrueba.model_validate(base)


def test_hora_descartada_entre_parentesis_no_es_dato():
    caso = _caso(id="PR-53", origen="EP-36", cita="pospone 10 minutos", dado="Toma con hora_programada 09:00, ya pospuesta una vez",
                 cuando="Se pospone de nuevo", entonces="posponer_hasta sigue 09:10", calculo="09:00 + 10 min = 09:10 (no 09:20)")
    textos = [t for _, t in coherencia.problemas_calculo_y_caso(caso, caso.cita, [])]
    assert not any("09:20" in t for t in textos)


def test_404_sin_datos_es_rechazo_de_permiso():
    caso = _caso(id="PR-110", clase="permiso", entonces="404 sin datos del perfil 1; no se crea invitación.")
    assert coherencia.problemas_clase(caso) == []
    assert coherencia.problemas_clase(_caso(clase="permiso", entonces="404; el examen no existe.")) != []


def test_ya_no_es_vigente_es_rechazo():
    assert coherencia.veredicto("El enlace ya no es vigente.") == "rechaza"
    assert coherencia.veredicto("El enlace es vigente.") == "acepta"


def test_posponer_de_10_minutos_no_es_un_limite():
    assert coherencia.umbrales("Botón Tomado y botón Posponer de 10 minutos") == []
    assert coherencia.umbrales("aviso al cuidador a los 30 minutos") == ["30"]
    casos = [_caso(calculo="09:00 + 10 min = 09:10 → acepta", entonces="200, pospuesta hasta 09:10")]
    assert origen.lado_que_falta("Botón Tomado y botón Posponer de 10 minutos", casos) is None
