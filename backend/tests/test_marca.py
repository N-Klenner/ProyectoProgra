"""T99: la API se presenta como ThinkIT en todo lo que llega al usuario."""

import re
from pathlib import Path

from app.marca import MARCA

APP = Path(__file__).resolve().parent.parent / "app"
ANTERIOR = re.compile(r"\b" + "Ide" + r"ator\b")  # armado por partes para no encontrarse a sí misma


def test_el_nombre_anterior_no_aparece_en_la_api():
    con_nombre_anterior = [str(p.relative_to(APP)) for p in APP.rglob("*.py") if ANTERIOR.search(p.read_text(encoding="utf-8"))]
    assert con_nombre_anterior == []


def test_la_documentacion_de_la_api_usa_la_marca(nuevo_cliente):
    cliente = nuevo_cliente()
    assert cliente.get("/openapi.json").json()["info"]["title"] == f"{MARCA} API"
