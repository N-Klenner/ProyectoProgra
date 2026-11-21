"""T109: una respuesta de Qwen 9B con la forma equivocada ya no traba el turno.

Caso real (prueba de Nico, 21-11, con LM Studio): al responder P-006 («¿Cómo sabrás que el producto está
cumpliendo su propósito?») la IA devolvió en resultados_esperados una «meta» como objeto, donde el esquema pide
un texto. La repitió en los 3 intentos, la API respondió 502 y la pantalla quedó esperando. La salida exacta
de la tercera llamada está en tests/datos/qwen_p006_resultados_esperados.json.
"""

import json
from pathlib import Path

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.aplicar import aplicar_cambios
from ideator.esquemas.respuestas import Cambio
from ideator.prompts.constructor import descripcion_campos
from ideator.proveedores import ProveedorFalso

SALIDA_QWEN = (Path(__file__).parent / "datos" / "qwen_p006_resultados_esperados.json").read_text(encoding="utf-8")
RESPUESTA = (
    "Que una persona encuentre la farmacia más barata con stock en menos de 2 minutos desde que abre la app, y que "
    "casi todos los datos que se muestran (digamos un 95 %) tengan menos de 6 horas."
)


def _proyecto_en_p006() -> tuple[Proyecto, str]:
    proyecto = Proyecto.nuevo("Caso prueba farmacias 01", "Quiero hacer una app para comparar precios de remedios.")
    for i in range(5):
        proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto=f"¿Pregunta {i + 1}?").estado = EstadoPregunta.RESPONDIDA
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Cómo sabrás que el producto está cumpliendo su propósito?")
    assert pregunta.id == "P-006"
    return proyecto, pregunta.id


def test_la_salida_exacta_de_qwen_se_registra_al_primer_intento():
    proyecto, codigo = _proyecto_en_p006()
    falso = ProveedorFalso([SALIDA_QWEN])
    resultado = Orquestador(proyecto, falso).responder(codigo, RESPUESTA)
    assert resultado.reintentos == 0 and len(falso.llamadas) == 1
    resultados = proyecto.etapas[Etapa.PRODUCTO].artefacto["resultados_esperados"]
    # Nada se pierde: el objeto «meta» queda escrito como texto, con todos sus datos.
    assert resultados[0]["meta"] == "tipo: tiempo; unidad: segundos; valor_maximo: 120"
    assert resultados[1]["meta"] == "tipo: porcentaje_frescura; valor_minimo: 0.95; horas_maximas: 6"
    assert resultados[0]["criterio"].startswith("El tiempo transcurrido entre abrir la app")
    assert "P-006" in [p.id for p in resultado.preguntas_resueltas]
    assert len(resultado.preguntas_nuevas) == 2


def test_tambien_se_ajusta_un_texto_suelto_donde_va_una_lista_y_un_numero_donde_va_texto():
    cambios = [
        Cambio(campo="plataformas", valor="Android", respaldo="x"),
        Cambio(campo="resultados_esperados", valor=[{"criterio": "Rapidez", "meta": 120}], respaldo="x"),
    ]
    nuevo, errores, campos = aplicar_cambios({}, cambios, ARTEFACTOS[Etapa.PRODUCTO])
    assert errores == [] and campos == ["plataformas", "resultados_esperados"]
    assert nuevo["plataformas"] == ["Android"]
    assert nuevo["resultados_esperados"] == [{"criterio": "Rapidez", "meta": "120"}]


def test_lo_que_no_es_un_problema_de_forma_sigue_siendo_un_error():
    cambios = [Cambio(campo="resultados_esperados", valor=[{"meta": "sin criterio"}], respaldo="x")]
    nuevo, errores, _ = aplicar_cambios({}, cambios, ARTEFACTOS[Etapa.PRODUCTO])
    assert nuevo == {} and any("criterio" in e for e in errores)


def test_la_ia_ve_la_forma_de_cada_elemento():
    """La causa de fondo: la IA solo veía «list[ResultadoEsperado]» y adivinaba la estructura."""
    campos = descripcion_campos(ARTEFACTOS[Etapa.PRODUCTO])
    assert "Cada elemento: {criterio: str, meta: str}" in campos["resultados_esperados"]
    assert "criterios_aceptacion: list[str]" in campos["requisitos_funcionales"]
    assert "Forma: {ruta_base:" in descripcion_campos(ARTEFACTOS[Etapa.API])["convenciones"]
    assert campos["plataformas"].startswith("list[str].") and "Cada elemento" not in campos["plataformas"]
    assert json.loads(SALIDA_QWEN)["cambios"][0]["campo"] == "resultados_esperados"
