"""T100: los agentes se presentan como ThinkIT y los documentos dicen «Generado por ThinkIT»."""

import re
from pathlib import Path

from ideator.exportar import renderizar
from ideator.marca import MARCA
from ideator.prompts.textos import REGLAS_COMUNES, REGLAS_CONSTRUCTOR, REGLAS_PRUEBAS, SISTEMA_PREPARACION

PAQUETE = Path(__file__).resolve().parent.parent / "ideator"
ANTERIOR = re.compile(r"\b" + "Ide" + r"ator\b")  # armado por partes para no encontrarse a sí misma


def test_el_nombre_anterior_no_aparece_en_el_nucleo():
    archivos = [*PAQUETE.rglob("*.py"), *PAQUETE.rglob("*.j2")]
    assert len(archivos) > 20
    con_nombre_anterior = [str(p.relative_to(PAQUETE)) for p in archivos if ANTERIOR.search(p.read_text(encoding="utf-8"))]
    assert con_nombre_anterior == []


def test_cada_agente_se_presenta_como_thinkit():
    assert REGLAS_COMUNES.startswith(f"Eres el Entrevistador de {MARCA}")
    assert REGLAS_CONSTRUCTOR.startswith(f"Eres el Constructor de {MARCA}")
    assert REGLAS_PRUEBAS.startswith(f"Eres el Gestor de pruebas de {MARCA}")
    assert SISTEMA_PREPARACION.startswith(f"Eres el Constructor de {MARCA}, en su revisión final")


def test_los_documentos_dicen_generado_por_thinkit(proyecto_completo):
    docs = renderizar(proyecto_completo)
    assert set(docs) >= {"especificacion-producto.md", "arquitectura.md", "pruebas.md"}
    for nombre, texto in docs.items():
        assert f"> Generado por {MARCA} · " in texto, nombre
        assert not ANTERIOR.search(texto), nombre
