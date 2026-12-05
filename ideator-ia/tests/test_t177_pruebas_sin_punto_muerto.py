"""T177 (ensayo 5 Salud Familiar, 5-dic): la Revisión no podía generar por pendientes de Pruebas que no había cómo
corregir.
- 10 pruebas de borde «no traen el cálculo» aunque el «Dado» ya dice el valor (PR-03 con 7 caracteres, PR-38 con
  10485761 bytes): ahora es advertencia; sin ningún número en los datos sigue siendo error.
- PR-19 «cumple 18 el 2025-03-11»: el aniversario de la fecha de nacimiento del «Dado» no es un dato inventado.
- RN-08 «Cada cuidador tiene su propia cuenta con correo y contraseña» pedía una prueba de borde o de error, y la de
  error se descartaba porque su resultado no está en el texto de la regla: punto muerto. Una regla sin número ni
  condición no exige borde."""
from __future__ import annotations

from ideator.esquemas.artefactos import CasoPrueba
from ideator.orquestador import coherencia, origen


def _caso(**kw):
    base = {"id": "PR-01", "nombre": "x", "clase": "borde", "origen": "EP-01", "cita": "", "dado": "", "cuando": "", "entonces": ""}
    base.update(kw)
    return CasoPrueba.model_validate(base)


def test_sin_calculo_con_el_valor_en_el_dado_es_advertencia():
    caso = _caso(id="PR-03", cita="422 La contraseña tiene menos de 8 caracteres.",
                 dado="Correo nuevo 'borde7@ejemplo.test' y contraseña 'abcdefg' (7 caracteres).",
                 cuando="POST /auth/registro.", entonces="422. No se crea la cuenta.")
    hallazgos = coherencia.problemas_calculo(caso)
    assert hallazgos and all(sev == "advertencia" for sev, _ in hallazgos)


def test_sin_calculo_y_sin_numeros_sigue_siendo_error():
    caso = _caso(id="PR-04", cita="422 La contraseña tiene menos de 8 caracteres.",
                 dado="Una contraseña corta.", cuando="POST /auth/registro.", entonces="422.")
    assert ("error" in {sev for sev, _ in coherencia.problemas_calculo(caso)})


def test_cumpleanos_derivado_de_la_fecha_de_nacimiento():
    caso = _caso(id="PR-19", origen="EP-06", cita="422 La fecha de nacimiento indica menos de 18 años.",
                 dado="Carolina autenticada (administradora). Fecha de nacimiento 2007-03-11; hoy 2025-03-10. Autorización completa.",
                 cuando="POST /perfiles con esos datos.", entonces="422. No se inserta perfil ni autorización.",
                 calculo="2025-03-10 − 2007-03-11 = 17 años (cumple 18 el 2025-03-11); 17 < 18 → 422.")
    textos = [t for _, t in coherencia.problemas_calculo(caso)]
    assert not any("2025-03-11" in t for t in textos), textos


def test_una_fecha_que_no_sale_de_los_datos_si_se_senala():
    caso = _caso(id="PR-19", origen="EP-06", cita="422 La fecha de nacimiento indica menos de 18 años.",
                 dado="Fecha de nacimiento 2007-03-11; hoy 2025-03-10.", cuando="POST /perfiles.", entonces="422.",
                 calculo="2025-04-02 − 2007-03-11 = 18 años; 17 < 18 → 422.")
    assert any("2025-04-02" in t for _, t in coherencia.problemas_calculo(caso))


def test_regla_sin_condicion_no_exige_borde():
    assert not origen.regla_con_condicion("Cada cuidador (administrador o colaborador) tiene su propia cuenta con correo y contraseña.")
    assert origen.regla_con_condicion("El enlace del resumen vence a las 24 horas.")
    assert origen.regla_con_condicion("Un colaborador solo revoca los resúmenes que él creó.")
    assert origen.regla_con_condicion("No se confirma un examen sin fecha.")
