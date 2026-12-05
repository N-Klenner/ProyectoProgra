"""T167 (ensayo 3 Salud Familiar, 4-dic): 8 de 13 pendientes de Pruebas eran falsos."""
from types import SimpleNamespace

from ideator.orquestador.coherencia import calculo_falso, problemas_calculo, umbrales


def _caso(**k):
    base = dict(id="PR-X", clase="borde", cita="", calculo="", dado="", cuando="", entonces="", nombre="")
    base.update(k)
    return SimpleNamespace(**base)


def test_sumar_48_horas_con_fechas():
    assert calculo_falso("2025-06-01 09:00 + 48 h = 2025-06-03 09:00") is None
    assert calculo_falso("2025-06-01 09:00 + 48 h = 2025-06-02 09:00") is not None


def test_la_cuenta_puede_usar_fechas_dd_mm_y_sus_propios_resultados():
    c = _caso(cita="Aviso al cuidador a los 30 minutos sin confirmación", dado="Toma 4: hora 10/06/2025 11:29. Ahora 10/06/2025 12:00.",
              entonces="Sí corresponde aviso.", calculo="2025-06-10 11:29 + 30 min = 2025-06-10 11:59; 12:00 ≥ 11:59 → aviso")
    assert problemas_calculo(c) == []


def test_formato_de_24_horas_no_es_un_limite():
    assert umbrales("Las fechas van en formato dd/mm/aaaa y las horas en formato de 24 h.") == []
    assert umbrales("El enlace vence a las 24 horas") == ["24"]


def test_comparar_fecha_y_hora_dd_mm():
    assert calculo_falso("03/06/2025 08:59 < 03/06/2025 09:00 → vigente") is None
    assert calculo_falso("03/06/2025 09:01 < 03/06/2025 09:00") is not None
    assert calculo_falso("01/06/2025 09:00 + 48 h = 03/06/2025 09:00") is None
