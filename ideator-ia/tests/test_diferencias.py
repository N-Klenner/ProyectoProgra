"""T82: qué cambió entre dos versiones de un artefacto, en lenguaje de la persona."""

import copy

from conftest import API, DATOS, PRODUCTO

from ideator.diferencias import diferencias, diferencias_etapa, resumen
from ideator.esquemas.comunes import Etapa


def _textos(antes, despues, etapa=None):
    cambios = diferencias_etapa(etapa, antes, despues) if etapa else diferencias(antes, despues)
    return [c.texto for c in cambios]


def test_entidades_atributos_y_relaciones():
    nuevo = copy.deepcopy(DATOS)
    nuevo["entidades"].append({"nombre": "reserva", "atributos": [{"nombre": "id", "tipo": "BIGINT", "pk": True}]})
    nuevo["entidades"][0]["atributos"][0]["tipo"] = "INTEGER"
    nuevo["entidades"][0]["atributos"].append({"nombre": "sitio_web", "tipo": "TEXT"})
    quitada = nuevo["entidades"].pop(1)["nombre"]
    nuevo["relaciones"][0]["cardinalidad"] = "N:M"
    textos = _textos(DATOS, nuevo, Etapa.DATOS)
    assert "Entidades: agregó «reserva»" in textos
    assert f"Entidades: quitó «{quitada}»" in textos
    assert "Entidades: cambió «cadena» (atributos: agregó «sitio_web»; cambió «id» (tipo: SMALLINT → INTEGER))" in textos
    assert "Relaciones: cambió «cadena → sucursal» (cardinalidad: 1:N → N:M)" in textos


def test_cambiar_el_orden_no_es_un_cambio():
    nuevo = copy.deepcopy(DATOS)
    nuevo["entidades"].reverse()
    assert diferencias_etapa(Etapa.DATOS, DATOS, nuevo) == []


def test_textos_y_valores_por_defecto():
    nuevo = copy.deepcopy(PRODUCTO)
    nuevo["mvp_incluye"].append("Alertas")
    nuevo["mvp_excluye"] = []
    nuevo["problema"] = "Otro problema"
    nuevo["requisitos_funcionales"][0]["prioridad"] = "media"  # es el valor por defecto: no cambia nada
    textos = _textos(PRODUCTO, nuevo, Etapa.PRODUCTO)
    assert "MVP incluye: agregó «Alertas»" in textos
    assert any(t.startswith("MVP excluye: quitó «") for t in textos)
    assert any(t.startswith("Problema: ") and t.endswith("→ Otro problema") for t in textos)
    assert not any("RF-01" in t for t in textos)


def test_endpoints_se_nombran_con_metodo_y_ruta():
    nuevo = copy.deepcopy(API)
    nuevo["endpoints"][0]["respuestas"].append({"codigo": 429, "cuando": "Demasiadas solicitudes"})
    textos = _textos(API, nuevo, Etapa.API)
    assert len(textos) == 1
    assert textos[0].startswith("Endpoints: cambió «EP-01 (GET ")
    assert textos[0].endswith("(respuestas: agregó «429»)")


def test_resumen_limita_la_cantidad():
    antes = {"restricciones": []}
    despues = {"restricciones": [f"R{i}" for i in range(50)]}
    datos = resumen(antes, despues, maximo=10)
    assert len(datos["cambios"]) == 10 and datos["cambios_omitidos"] == 40
    assert datos["cambios"][0] == {"tipo": "agregado", "seccion": "Restricciones", "elemento": "R0", "texto": "Restricciones: agregó «R0»"}


def test_artefacto_vacio_a_completo():
    textos = _textos(None, PRODUCTO, Etapa.PRODUCTO)
    assert textos[0] == "Nombre del producto: definió «Comparador de Farmacias RM»"
    assert "Usuarios: agregó «U-01 (Persona)»" in textos
