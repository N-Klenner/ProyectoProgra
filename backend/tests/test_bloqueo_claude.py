"""T76: con Claude, el bloqueo del proyecto cubre también el reintento de red que hace el SDK."""

from ideator.config import Config as ConfigIA

from app.main import crear_contexto_ia


def test_bloqueo_con_lmstudio_no_cambia():
    contexto = crear_contexto_ia(ConfigIA(proveedor="lmstudio", timeout_s=600, max_reintentos=2))
    assert contexto.bloqueo_segundos == 600 * 3 + 100


def test_bloqueo_con_claude_cuenta_el_reintento_de_red():
    contexto = crear_contexto_ia(ConfigIA(proveedor="claude", timeout_s=600, max_reintentos=2))
    assert contexto.bloqueo_segundos == 600 * 3 * 2 + 100
