"""T147: cálculos de las pruebas que el chequeo leía mal (caso Salud Familiar, 4-dic).

- Horas con segundos: «09:35:00 + 30 min = 10:05:00» se leía «35:00 + 30 min = 10:05».
- Miles con espacio: «10 485 760 ≤ 10 485 760» se leía «760 ≤ 10».
- Rangos: «de 1 a 168 horas» tiene dos límites; la prueba del borde de abajo no «usaba el número de la regla».
- Datos de ejemplo que llegan como lista de objetos se guardan como JSON.
Los ejemplos son de rubros distintos a propósito.
"""

from __future__ import annotations

import json

from ideator.esquemas.artefactos import ArtefactoPruebas, CasoPrueba
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.aplicar import aplicar_cambios
from ideator.orquestador.coherencia import calculo_falso, problemas_calculo, umbrales


def test_horas_con_segundos():
    assert calculo_falso("09:35:00 + 30 min = 10:05:00; 10:04:59 es antes → vigente") is None
    assert calculo_falso("09:00 + 30 min = 09:30; 09:29:59 < 09:30 → no avisa; 09:30:00 ≥ 09:30 → avisa") is None
    assert calculo_falso("04/12/2026 08:00 + 24 h = 05/12/2026 08:00; 07:59:59 < 08:00 → vigente") is None
    assert calculo_falso("18:00:30 > 18:00:45") == "18:00:30 > 18:00:45"
    assert calculo_falso("23:50 + 20 min = 00:10") is None


def test_miles_con_espacio():
    assert calculo_falso("10 MB = 10 485 760 bytes; 10 485 760 ≤ 10 485 760 y 20 ≤ 20 páginas → acepta") is None
    assert calculo_falso("1 500 000 > 2 000 000") == "1500000 > 2000000"


def test_rango_tiene_dos_limites():
    assert umbrales("Intervalos de 1 a 168 horas.") == ["1", "168"]
    assert umbrales("Una reserva dura entre 30 y 90 minutos.")[:2] == ["30", "90"]
    caso = CasoPrueba.model_validate({
        "id": "PR-01", "nombre": "Intervalo cero", "tipo": "unitaria", "clase": "borde", "origen": "RF-04",
        "cita": "Intervalos de 1 a 168 horas", "dado": "Pauta cada 0 h", "cuando": "Se guarda",
        "entonces": "Se rechaza", "calculo": "0 h; 0 < 1 → rechaza",
    })
    assert not [d for _s, d in problemas_calculo(caso) if "no usa el número" in d]


def test_registros_como_lista_quedan_como_json():
    datos = {"nombre": "socios", "entidad": "socio", "registros": [{"id": 1, "nombre": "Ana"}]}
    nuevo, errores, _ = aplicar_cambios({}, [Cambio(campo="datos_prueba", valor=[datos])], ArtefactoPruebas)
    assert errores == []
    assert json.loads(nuevo["datos_prueba"][0]["registros"]) == [{"id": 1, "nombre": "Ana"}]


def test_fechas_y_cantidades_compuestas():
    assert calculo_falso("04/12/2026 − 12 meses = 04/12/2025; 04/12/2025 ≥ 04/12/2025 → entra; 03/12/2025 < 04/12/2025 → fuera") is None
    assert calculo_falso("05/12/2025 < 04/12/2025") == "05/12/2025 < 04/12/2025"
    assert calculo_falso("04/12/2026 − 03/12/1906 = 120 años y 1 día; 120 años y 1 día > 120 → rechaza") is None
    assert calculo_falso("3 h > 5 h") == "3 h > 5 h"


def test_datos_de_la_prueba_citada_en_el_dado_cuentan():
    base = {"tipo": "funcional", "clase": "borde", "origen": "RN-01", "cita": "El aviso sale a los 30 minutos",
            "entonces": "No se crea el aviso"}
    primera = CasoPrueba.model_validate({**base, "id": "PR-07", "nombre": "Aviso", "dado": "Turno de las 09:00 sin confirmar",
                                         "cuando": "Corre el proceso a las 09:30", "calculo": "09:00 + 30 min = 09:30; 09:30 ≥ 09:30 → avisa",
                                         "entonces": "Se crea el aviso"})
    segunda = CasoPrueba.model_validate({**base, "id": "PR-08", "nombre": "Antes", "dado": "Mismo caso de PR-07 a las 09:29:59",
                                         "cuando": "Corre el proceso", "calculo": "09:00 + 30 min = 09:30; 09:29:59 < 09:30 → no avisa"})
    otras = {"PR-07": primera, "PR-08": segunda}
    assert not [d for _s, d in problemas_calculo(segunda, otras=otras) if "no está en su «Dado»" in d]
    assert [d for _s, d in problemas_calculo(segunda) if "no está en su «Dado»" in d]


def test_maximo_incluido_con_miles():
    caso = CasoPrueba.model_validate({
        "id": "PR-29", "nombre": "Archivo de 10 MB", "tipo": "funcional", "clase": "borde", "origen": "RF-02",
        "cita": "Se aceptan archivos de hasta 10 MB", "dado": "Archivo de 10 485 760 bytes", "cuando": "Se sube",
        "entonces": "Se acepta el archivo.", "calculo": "10 MB = 10 485 760 bytes; 10 485 760 ≤ 10 485 760 → acepta",
    })
    assert problemas_calculo(caso) == []
