"""T161: falsos pendientes de Pruebas vistos en el ensayo Salud Familiar (4-dic)."""
from ideator.orquestador.coherencia import calculo_falso, _RECHAZO_DE_PERMISO
from ideator.orquestador.coherencia import _norma as normalizar


def test_comparacion_negada_no_es_falsa():
    assert calculo_falso("8 caracteres; 8 < 8 → no; acepta") is None


def test_suma_de_dias_con_hora():
    assert calculo_falso("2025-06-10 14:00 + 7 días = 2025-06-17 14:00") is None


def test_permiso_por_404_o_boton_oculto():
    for t in ["404; no revela que existe", "No aparece el botón Revocar enlace", "Colaborador: no permitido"]:
        assert _RECHAZO_DE_PERMISO.search(normalizar(t)), t
