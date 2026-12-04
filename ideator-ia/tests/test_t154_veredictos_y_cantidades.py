"""T154 (ensayo Salud Familiar, 4-dic): veredictos con negación, cantidades con varias unidades, bytes y pruebas con
los dos lados del límite."""
from ideator.orquestador import coherencia, origen
from ideator.esquemas.artefactos import CasoPrueba


def test_negacion_de_aceptar_es_rechazo():
    assert coherencia.veredicto("Resultado: vencida; no se puede aceptar y usada_at sigue nulo") == "rechaza"
    assert coherencia.veredicto("No debe aceptarse el archivo") == "rechaza"
    assert coherencia.veredicto("La invitación está expirada") == "rechaza"
    assert coherencia.veredicto("Se acepta y se guarda") == "acepta"


def test_cantidades_compuestas():
    assert coherencia.calculo_falso("48 h 0 min 1 s > 48 h") is None
    assert coherencia.calculo_falso("2 días y 3 h > 50 h") is None
    assert coherencia.calculo_falso("47 h 59 min > 48 h") is not None
    assert coherencia.calculo_falso("6 h > 12 h") is not None


def test_bytes_y_megabytes():
    assert coherencia.calculo_falso("10485760 ≤ 10 M") is None
    assert coherencia.calculo_falso("10 485 761 > 10 MB") is None
    assert coherencia.calculo_falso("10 000 000 ≤ 10 MB") is None
    assert coherencia.calculo_falso("11 MB > 10 MB") is None
    assert coherencia.calculo_falso("9 MB > 10 MB") is not None
    assert coherencia.calculo_falso("20 000 000 ≤ 10 MB") is not None


def test_vigente_y_vencido_son_los_dos_lados():
    assert coherencia.veredicto("vigente") == "acepta"
    assert coherencia.veredicto("ya no está vigente") == "rechaza"
    caso = CasoPrueba(id="PR-64", nombre="Enlace a las 24 h", clase="borde", origen="RF-06", cita="x",
                      dado="d", cuando="c", entonces="Vigente a las 09:59; vencido a las 10:00",
                      calculo="24 h = límite → vencido; 11/04 09:59 − 10/04 10:00 = 23 h 59 min → vigente")
    assert origen._veredictos_de(caso) == {"acepta", "rechaza"}


def test_una_prueba_con_varios_resultados_cuenta_todos():
    caso = CasoPrueba(id="PR-22", nombre="Tamaño", clase="borde", origen="RF-02", cita="x", dado="d", cuando="c",
                      entonces="El primero se acepta; el segundo se rechaza",
                      calculo="10 485 760 ≤ 10 485 760 → aceptado. 10 485 761 > 10 485 760 → rechazo")
    assert origen._veredictos_de(caso) == {"acepta", "rechaza"}
    assert origen.lado_que_falta("El archivo pesa máximo 10 MB", [caso]) is None
