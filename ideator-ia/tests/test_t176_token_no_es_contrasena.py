"""T176 (ensayo 4 Salud Familiar): un «token_hash» de invitaciones o enlaces no es una contraseña.

Antes, arquitectura.md decía «guarda la contraseña demo1234» para cada fila de invitaciones (todas con el mismo hash
en una columna UNIQUE) y la §14 mandaba a entrar con correos de destino, ids y usuario_id mezclados.
"""
from __future__ import annotations

from test_t136_arranca_sin_arreglos import _web_monolito  # noqa: F401
from conftest import completar_hasta  # noqa: F401
from ideator.esquemas.comunes import Etapa
from ideator.exportar import renderizar


def _con_tokens(proyecto):
    _web_monolito(proyecto)
    pruebas = proyecto.etapas[Etapa.PRUEBAS].artefacto
    pruebas["datos_prueba"].append({
        "nombre": "invitaciones_de_ejemplo", "entidad": "invitacion", "proposito": "pruebas",
        "registros": '[{"id": 1, "correo_destino": "elena@ejemplo.cl", "token_hash": "hash-inv-1", "usuario_id": 3},'
                     ' {"id": 2, "correo_destino": "elena@ejemplo.cl", "token_hash": "hash-inv-2", "usuario_id": 1}]',
    })
    return proyecto


def test_la_puesta_en_marcha_no_manda_a_entrar_con_tokens(proyecto):
    documento = renderizar(_con_tokens(proyecto))["arquitectura.md"]
    paso4 = next(l for l in documento.splitlines() if l.startswith("4. Se puede entrar"))
    assert "`pedro`" in paso4 and "elena@ejemplo.cl" not in paso4 and "`3`" not in paso4
    assert "contraseña `demo1234` procesada" in documento  # la de personal sigue
    linea = next(l for l in documento.splitlines() if "invitaciones_de_ejemplo" in l and "marcador" in l)
    assert "token en claro" in linea and "`hash-inv-1`" in linea and "demo1234" not in linea


def test_pruebas_explica_el_token_en_claro(proyecto):
    documento = renderizar(_con_tokens(proyecto))["pruebas.md"]
    linea = next(l for l in documento.splitlines() if "invitaciones_de_ejemplo" in l and "marcador" in l)
    assert "token en claro" in linea and "demo1234" not in linea
    assert "`clave_hash` es un marcador" in documento
