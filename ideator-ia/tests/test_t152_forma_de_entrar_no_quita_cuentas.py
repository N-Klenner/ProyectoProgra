"""T152: dejar fuera UNA forma de entrar no significa que la app no tenga cuentas (Salud Familiar, 4-dic-2026).

«Inicio de sesión con cuenta de Google o Apple» en «MVP excluye» dejaba 58 errores falsos «la app no tiene cuentas»
en Datos, API y Frontend, que bloqueaban generar los documentos.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoArquitectura, ArtefactoDatos, ArtefactoFrontend, ArtefactoProducto
from ideator.orquestador import coherencia

USUARIOS = [
    {"id": "U-01", "nombre": "Cuidador administrador", "descripcion": "Crea perfiles e invita apoyos."},
    {"id": "U-02", "nombre": "Titular del perfil", "descripcion": "Confirma sus tomas."},
]


@pytest.mark.parametrize("excluye", [
    "Inicio de sesión con cuenta de Google o Apple",
    "Login con Facebook",
    "Entrar con huella digital o Face ID",
    "Registro mediante redes sociales",
    "Acceso con Clave Única",
    "Google login",
    "Autenticación de dos factores por SMS",
])
def test_excluir_una_forma_de_entrar_no_quita_las_cuentas(excluye):
    p = ArtefactoProducto.model_validate({"usuarios": USUARIOS, "mvp_excluye": [excluye]})
    assert coherencia.frase_sin_cuentas(p) is None


@pytest.mark.parametrize("excluye", [
    "Inicio de sesión", "Sin registro de cuentas", "Login", "No hay cuentas: el pedido llega por WhatsApp",
])
def test_excluir_las_cuentas_sigue_valiendo(excluye):
    p = ArtefactoProducto.model_validate({"usuarios": USUARIOS, "mvp_excluye": [excluye]})
    assert coherencia.frase_sin_cuentas(p)


def test_caso_real_salud_familiar_sin_errores_de_cuentas():
    datos = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412.json").read_text(encoding="utf-8"))
    producto = ArtefactoProducto.model_validate(datos["producto"])
    producto.mvp_excluye.append("Inicio de sesión con cuenta de Google o Apple")
    salida = coherencia.problemas_alcance(
        producto, ArtefactoDatos.model_validate(datos["datos"]), ArtefactoApi.model_validate(datos["api"]),
        ArtefactoFrontend.model_validate(datos["frontend"]), ArtefactoArquitectura.model_validate(datos["arquitectura"]),
    )
    textos = [t for lista in salida.values() for _, t in lista]
    assert not [t for t in textos if "Google o Apple" in t]
