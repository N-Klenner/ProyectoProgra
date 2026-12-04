"""T158 (ensayo Salud Familiar 4-dic, tarde): con un enunciado detallado el primer turno registra todo lo explícito.

Antes solo podía llenar nombre, resumen, problema y contexto: ThinkIT preguntaba lo que ya estaba escrito y tras 20
preguntas Producto tenía 2 requisitos, numerados distinto que la idea (RF01 a RF06)."""
import json
from pathlib import Path

from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.orquestador import MAX_TOKENS_INICIO_DETALLADA, idea_detallada
from ideator.proveedores import ProveedorFalso

IDEA = (Path(__file__).parent / "datos" / "salud_familiar_0412.json")
IDEA = json.loads(IDEA.read_text(encoding="utf-8"))["idea"]
PREGUNTAS = [{"texto": "¿Cuánto dura la sesión?", "bloqueante": False}]


def _contexto(llamada):
    texto = llamada["mensajes"][-1]["content"]
    return json.loads(texto.split("CONTEXTO DEL PROYECTO (JSON):\n", 1)[1].split("\n\nMENSAJE DEL USUARIO:\n", 1)[0])


class Topes(ProveedorFalso):
    def __init__(self, *r):
        super().__init__(list(r))
        self.topes = []

    def generar_json_limitado(self, sistema, mensajes, esquema, nombre_esquema, max_tokens):
        if nombre_esquema != "consulta_cobertura":
            self.topes.append(max_tokens)
        return self.generar_json(sistema, mensajes, esquema, nombre_esquema)


def test_el_enunciado_del_caso_es_detallado_y_una_idea_corta_no():
    assert idea_detallada(IDEA)
    assert not idea_detallada("Una app para que una familia anote sus gastos del mes.")
    assert idea_detallada("Módulos:\nRF01 Cuentas: registro.\nRF02 Carga: PDF.\nRF03 Historial: filtros.")


def test_con_enunciado_detallado_registra_los_requisitos_con_el_numero_de_la_idea():
    p = Proyecto.nuevo("Salud Familiar", IDEA)
    falso = Topes({"mensaje": "Registré los seis módulos.", "preguntas_nuevas": PREGUNTAS, "cambios": [
        {"campo": "requisitos_funcionales", "respaldo": "RF02 Carga de exámenes: PDF, JPEG o PNG hasta 10 MB y 20 páginas",
         "valor": [{"id": "RF-02", "descripcion": "Carga de exámenes", "prioridad": "alta",
                    "criterios_aceptacion": ["Acepta PDF, JPEG o PNG hasta 10 MB y 20 páginas."]}]},
        {"campo": "plataformas", "respaldo": "Debe haber app móvil (iPhone y Android) y web con la misma cuenta",
         "valor": ["iOS", "Android", "Web"]},
    ]})
    orq = Orquestador(p, falso, max_tokens_turno=3000)
    orq.iniciar()
    contexto = _contexto(falso.llamadas[0])
    assert {"requisitos_funcionales", "usuarios", "plataformas", "mvp_incluye"} <= set(contexto["campos_del_artefacto"])
    assert "MISMO número" in falso.llamadas[0]["mensajes"][-1]["content"]
    assert falso.topes == [MAX_TOKENS_INICIO_DETALLADA]
    producto = p.artefacto(Etapa.PRODUCTO)
    assert [r.id for r in producto.requisitos_funcionales] == ["RF-02"]
    assert producto.plataformas == ["iOS", "Android", "Web"]


def test_un_cambio_sin_cita_de_la_idea_se_sigue_descartando():
    p = Proyecto.nuevo("Salud Familiar", IDEA)
    falso = ProveedorFalso([{"mensaje": "x", "preguntas_nuevas": PREGUNTAS, "cambios": [
        {"campo": "integraciones", "respaldo": "integración directa con la clínica Alemana por API", "valor": [{"nombre": "Clínica Alemana", "proposito": "x"}]}]}])
    Orquestador(p, falso).iniciar()
    assert not p.artefacto(Etapa.PRODUCTO).integraciones
