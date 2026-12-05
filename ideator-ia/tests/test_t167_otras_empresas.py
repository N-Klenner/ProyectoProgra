"""T167 (ensayo 3 Salud Familiar, 4-dic): «Inicio de sesión con cuentas de otras empresas» en MVP excluye se leía como
«sin cuentas» y dejaba 9 pendientes falsos en Datos (usuario, sesión, contrasena_hash…)."""
import pytest

from ideator.orquestador.coherencia import _excluye_una_forma_de_entrar, _norma


@pytest.mark.parametrize("frase", [
    "Inicio de sesión con cuentas de otras empresas",
    "Inicio de sesión con otras cuentas",
    "Inicio de sesión con cuentas de terceros",
    "Registro mediante cuentas externas",
    "Inicio de sesión con cuenta de Google o Apple",
])
def test_dejar_fuera_una_forma_de_entrar_no_quita_las_cuentas(frase):
    assert _excluye_una_forma_de_entrar(_norma(frase))


@pytest.mark.parametrize("frase", ["Cuentas de usuario", "Sin cuentas ni inicio de sesión"])
def test_sin_cuentas_de_verdad_se_sigue_viendo(frase):
    assert not _excluye_una_forma_de_entrar(_norma(frase))
