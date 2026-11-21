"""T125: el primer turno usa un prompt propio y corto, sin perder lo que el turno necesita.

Caso de Nico (21-11): en el notebook, Qwen3.5 9B procesó ~4100 tokens de entrada a ~58 por segundo (70 s) antes de
escribir la primera letra del primer turno. Estas pruebas fijan que el prompt nuevo sea mucho más corto, que conserve
las reglas que se usan al escribir las primeras preguntas (T69, T110, T112, T65) y que los turnos siguientes sigan
recibiendo las reglas completas. Se prueban ideas de tres rubros distintos para no ajustarlo a uno.
"""

from __future__ import annotations

import json

import pytest

from ideator.esquemas.artefactos import ARTEFACTOS
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.orquestador import MAX_TOKENS_INICIO
from ideator.orquestador.respaldo import CAMPOS_INICIO
from ideator.prompts.constructor import descripcion_campos
from ideator.prompts.textos import PRIORIDADES_PRODUCTO, REGLAS_COMUNES
from ideator.proveedores import ProveedorFalso

IDEAS = [
    "Una página para que los clientes de mi peluquería reserven hora sin llamar por teléfono.",
    "Un sistema para que la biblioteca del colegio registre préstamos y devoluciones y avise los atrasos.",
    "Una app para que una familia anote sus gastos del mes y vea en qué se le va la plata.",
]

RESPUESTA = {
    "mensaje": "Hola. Entendí tu idea.",
    "preguntas_nuevas": [
        {"texto": "¿Quiénes la van a usar?", "bloqueante": False},
        {"texto": "¿Necesitan crear una cuenta?", "bloqueante": False},
        {"texto": "¿En qué la van a usar?", "bloqueante": False},
    ],
}


class Topes(ProveedorFalso):
    """Anota el tope de salida que pide cada llamada (generar_json_limitado, T115)."""

    def __init__(self, *respuestas):
        super().__init__(list(respuestas))
        self.topes: list[int | None] = []

    def generar_json_limitado(self, sistema, mensajes, esquema, nombre_esquema, max_tokens):
        if nombre_esquema != "consulta_cobertura":  # T129: la consulta de cobertura tiene su propio tope
            self.topes.append(max_tokens)
        return self.generar_json(sistema, mensajes, esquema, nombre_esquema)


def _caracteres(llamada: dict) -> int:
    return len(llamada["sistema"]) + sum(len(m["content"]) for m in llamada["mensajes"])


def _contexto(llamada: dict) -> dict:
    texto = llamada["mensajes"][-1]["content"]
    return json.loads(texto.split("CONTEXTO DEL PROYECTO (JSON):\n", 1)[1].split("\n\nMENSAJE DEL USUARIO:\n", 1)[0])


@pytest.mark.parametrize("idea", IDEAS)
def test_el_primer_turno_pesa_menos_de_la_mitad_que_un_turno_normal(idea):
    proyecto = Proyecto.nuevo("Proyecto", idea)
    falso = ProveedorFalso([RESPUESTA, {"mensaje": "Anotado."}])
    orquestador = Orquestador(proyecto, falso)
    orquestador.iniciar()
    orquestador.turno("Lo van a usar los clientes y el dueño.")
    inicio, turno = falso.llamadas
    assert _caracteres(inicio) < 0.5 * _caracteres(turno)
    # Lo que sí se usa en el primer turno sigue ahí, sin repetirse
    assert idea in inicio["mensajes"][-1]["content"]
    assert (inicio["sistema"] + inicio["mensajes"][-1]["content"]).count(PRIORIDADES_PRODUCTO) == 1
    # Los turnos siguientes reciben las reglas completas de siempre
    assert turno["sistema"].startswith(REGLAS_COMUNES)


def test_el_contexto_del_inicio_trae_solo_los_campos_que_se_pueden_llenar(orquestador, falso):
    falso.agregar(RESPUESTA)
    orquestador.iniciar()
    contexto = _contexto(falso.llamadas[0])
    assert set(contexto["campos_del_artefacto"]) == CAMPOS_INICIO
    descripciones = descripcion_campos(ARTEFACTOS[Etapa.PRODUCTO])
    assert all(contexto["campos_del_artefacto"][c] == descripciones[c] for c in CAMPOS_INICIO)
    assert contexto["cupo_preguntas_nuevas"] == 3
    assert contexto["etapa_actual"] == "producto" and contexto["idea_inicial"]


@pytest.mark.parametrize(
    "regla",
    [
        "UNA sola pregunta a la vez",  # T72
        "UNA sola oración corta",  # T69
        "sin jerga",  # T69
        "un solo signo de interrogación",
        '"opciones" (de 2 a 4',
        "no dentro del texto de la pregunta",
        'En "sugerencia" escribe una orientación breve',  # T112
        "No la dejes vacía",  # T112, T126: también en lo que únicamente sabe el usuario
        "NO nombres marcas, empresas, apps ni servicios concretos",  # T68
        "copia tal cual las palabras",  # T65
        "DESCARTA el cambio que no la trae",  # T65
        "como máximo una",  # T45
        "Ante la duda, NO es bloqueante",
        "Ninguna debe depender de la respuesta a otra",  # T72
        "no propones funciones ni soluciones",
    ],
)
def test_el_sistema_del_inicio_conserva_las_reglas_de_las_preguntas(orquestador, falso, regla):
    falso.agregar(RESPUESTA)
    orquestador.iniciar()
    assert regla in falso.llamadas[0]["sistema"]


def test_el_sistema_del_inicio_no_trae_reglas_que_no_se_usan(orquestador, falso):
    falso.agregar(RESPUESTA)
    orquestador.iniciar()
    sistema = falso.llamadas[0]["sistema"]
    for ausente in ("MENSAJES SIN SENTIDO", "preguntas_cerradas", "etapas aprobadas", "pendientes", "EP-01", "PANT-01"):
        assert ausente not in sistema, ausente


def test_el_inicio_pide_un_tope_de_salida_propio():
    proyecto = Proyecto.nuevo("Proyecto", IDEAS[0])
    falso = Topes(RESPUESTA, {"mensaje": "Anotado."})
    orquestador = Orquestador(proyecto, falso, max_tokens_turno=3000)
    orquestador.iniciar()
    orquestador.turno("Lo usan los clientes.")
    assert falso.topes == [MAX_TOKENS_INICIO, 3000]
    assert MAX_TOKENS_INICIO < 3000


def test_el_tope_del_inicio_no_sube_un_tope_general_mas_bajo():
    proyecto = Proyecto.nuevo("Proyecto", IDEAS[1])
    falso = Topes(RESPUESTA)
    Orquestador(proyecto, falso, max_tokens_turno=800).iniciar()
    assert falso.topes == [800]


def test_si_el_inicio_se_corta_se_pide_de_nuevo_mas_corto_y_sin_tope():
    """Igual que un turno (T115): la respuesta cortada no se reenvía."""
    proyecto = Proyecto.nuevo("Proyecto", IDEAS[2])

    class Cortado(Topes):
        def generar_json_limitado(self, sistema, mensajes, esquema, nombre_esquema, max_tokens):
            texto = super().generar_json_limitado(sistema, mensajes, esquema, nombre_esquema, max_tokens)
            self._anotar(fin="length")
            return texto

        def generar_json(self, sistema, mensajes, esquema, nombre_esquema):
            self._anotar(fin="stop")
            return super().generar_json(sistema, mensajes, esquema, nombre_esquema)

    falso = Cortado('{"mensaje": "Hola. Entendí', RESPUESTA)
    resultado = Orquestador(proyecto, falso, max_tokens_turno=3000).iniciar()
    assert falso.topes == [MAX_TOKENS_INICIO]
    assert len(falso.llamadas) == 2 and "se cortó" in falso.llamadas[1]["mensajes"][-1]["content"]
    assert len(resultado.preguntas_nuevas) == 3
