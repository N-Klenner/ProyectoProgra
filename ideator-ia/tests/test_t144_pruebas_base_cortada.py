"""T144: «Proponer» en Pruebas con un caso grande (Salud Familiar, 4-dic).

La primera parte de la propuesta por partes (T139) pedía el enfoque y los datos de ejemplo de TODO el modelo
(26 tablas, 51 requisitos, reglas y casos borde): se cortó en 32.000 tokens y la etapa terminó en 503 sin nada.
Ahora esa parte pide datos acotados y, si igual se corta, se pide una vez más con datos mínimos.
"""

from __future__ import annotations

from test_t139_pruebas_propuestas import REGLAS_GIMNASIO, _base, _caso, _con_reglas, _parte

from ideator.esquemas.comunes import Etapa
from ideator.orquestador import Orquestador
from ideator.prompts.textos import INSTRUCCION_PROPONER_BASE_PRUEBAS, INSTRUCCION_PROPONER_BASE_PRUEBAS_CORTA
from ideator.proveedores import ErrorProveedor, ErrorRespuestaCortada, ProveedorFalso


class _CortaLaPrimera(ProveedorFalso):
    admite_paralelo = True

    def __init__(self, respuestas, error=ErrorRespuestaCortada):
        super().__init__(respuestas)
        self.error = error
        self.cortadas = 0

    def generar_json(self, sistema, mensajes, esquema, nombre_esquema):
        if self.cortadas == 0:
            self.cortadas = 1
            self.llamadas.append({"mensajes": mensajes})
            raise self.error("La respuesta de Claude se cortó al llegar a max_tokens (32000).")
        return super().generar_json(sistema, mensajes, esquema, nombre_esquema)


def test_la_base_pide_datos_acotados():
    # T182: 3 a 5 por entidad, y hasta 15 si la especificación trae sus propios datos (el caso pide 8 exámenes).
    assert "3 a 5 registros por entidad" in INSTRUCCION_PROPONER_BASE_PRUEBAS and "hasta 15" in INSTRUCCION_PROPONER_BASE_PRUEBAS
    assert "como máximo 3 registros" in INSTRUCCION_PROPONER_BASE_PRUEBAS_CORTA


def test_si_la_base_se_corta_se_pide_de_nuevo_mas_corta_y_sigue():
    proyecto = _con_reglas(REGLAS_GIMNASIO)
    falso = _CortaLaPrimera([
        _base(),
        _parte(_caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres")),
        _parte(_caso("PR-01", "RN-06", "Un socio con la cuota vencida no puede reservar", "error", entonces="403")),
    ])
    resultado = Orquestador(proyecto, falso, paralelo=2).proponer()
    assert [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]] == ["PR-01", "PR-02"]
    assert "Escribí 2 pruebas" in resultado.mensaje
    assert "se cortó por larga" in falso.llamadas[1]["mensajes"][-1]["content"]


def test_otro_error_del_proveedor_no_se_reintenta():
    import pytest

    proyecto = _con_reglas(REGLAS_GIMNASIO)
    falso = _CortaLaPrimera([_base()], error=ErrorProveedor)
    with pytest.raises(ErrorProveedor):
        Orquestador(proyecto, falso, paralelo=2).proponer()
    assert len(falso.llamadas) == 1
