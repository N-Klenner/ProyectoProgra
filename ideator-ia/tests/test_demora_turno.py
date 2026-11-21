"""T115: un turno de conversación con un modelo local tarda lo justo.

- La respuesta trae solo lo que cambia: «campo+» agrega a una lista sin reenviarla.
- Un cambio que no se puede aplicar se descarta; no repite el turno entero.
- LM Studio se pide sin razonamiento previo, con tope de salida por turno, y cada llamada queda medida.
Sin vocabulario de un rubro: los ejemplos son genéricos.
"""

import json

import httpx

from conftest import completar_hasta
from ideator.esquemas.artefactos import ArtefactoArquitectura
from ideator.esquemas.comunes import Agente, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador import Orquestador
from ideator.orquestador.aplicar import agregar_a_lista, aplicar_cambios, campo_base
from ideator.proveedores import ProveedorFalso
from ideator.proveedores.lmstudio import ProveedorLMStudio

ESQUEMA = {"type": "object", "properties": {"mensaje": {"type": "string"}}, "required": ["mensaje"]}


# --- «campo+» -------------------------------------------------------------------------------------------


def test_agregar_textos_no_repite_lo_que_ya_esta():
    assert agregar_a_lista(["HTTPS", "Secretos en .env"], ["https", "Límite por IP"]) == ["HTTPS", "Secretos en .env", "Límite por IP"]
    assert agregar_a_lista(None, "Uno") == ["Uno"]


def test_agregar_objetos_reemplaza_el_del_mismo_nombre():
    actual = [{"nombre": "API", "decisiones": ["a"]}, {"nombre": "App", "decisiones": ["b"]}]
    nuevo = agregar_a_lista(actual, [{"nombre": "app", "decisiones": ["b", "c"]}, {"nombre": "Procesos", "decisiones": []}])
    assert [e["nombre"] for e in nuevo] == ["API", "app", "Procesos"]
    assert nuevo[1]["decisiones"] == ["b", "c"]


def test_campo_mas_en_el_artefacto():
    artefacto = ArtefactoArquitectura(seguridad=["HTTPS"], observabilidad=["Logs"]).model_dump(mode="json")
    nuevo, errores, campos = aplicar_cambios(
        artefacto, [Cambio(campo="seguridad+", valor=["No se guarda el historial"])], ArtefactoArquitectura
    )
    assert not errores and campos == ["seguridad"]
    assert nuevo["seguridad"] == ["HTTPS", "No se guarda el historial"] and nuevo["observabilidad"] == ["Logs"]
    assert campo_base(" seguridad+ ") == "seguridad"


def test_campo_mas_en_un_campo_de_texto_lo_reemplaza():
    artefacto = ArtefactoArquitectura(backend="Antes").model_dump(mode="json")
    nuevo, errores, _ = aplicar_cambios(artefacto, [Cambio(campo="backend+", valor="Después")], ArtefactoArquitectura)
    assert not errores and nuevo["backend"] == "Después"


def test_el_prompt_pide_solo_lo_que_cambia():
    import ideator.orquestador  # noqa: F401  (orden de importación del paquete)
    from ideator.prompts.textos import REGLAS_COMUNES, REGLAS_CONSTRUCTOR

    for reglas in (REGLAS_COMUNES, REGLAS_CONSTRUCTOR):
        assert "Envía SOLO los campos que cambian" in reglas and '"+" al final' in reglas
        assert "la lista entera, no solo lo nuevo" not in reglas


# --- Turno en Arquitectura ------------------------------------------------------------------------------


def _arquitectura():
    proyecto = completar_hasta(Proyecto.nuevo("Proyecto", "Una idea."), Etapa.PRUEBAS)
    equipo = {a: ProveedorFalso() for a in Agente}
    return proyecto, equipo, Orquestador(proyecto, equipo, max_tokens_turno=3000)


def test_respuesta_en_arquitectura_con_un_cambio_malo_es_una_sola_llamada():
    proyecto, equipo, orq = _arquitectura()
    antes = list(proyecto.etapas[Etapa.ARQUITECTURA].artefacto.get("seguridad") or [])
    equipo[Agente.CONSTRUCTOR].agregar({
        "mensaje": "Registré que no se guarda el historial.",
        "cambios": [
            {"campo": "seguridad+", "respaldo": "no", "valor": ["No se guarda el historial de búsquedas."]},
            {"campo": "despliegue", "respaldo": "", "valor": [{"sin_nombre": True}]},  # forma imposible
        ],
    })
    resultado = orq.turno("No hace falta guardar el historial")
    assert len(equipo[Agente.CONSTRUCTOR].llamadas) == 1 and resultado.reintentos == 0
    assert proyecto.etapas[Etapa.ARQUITECTURA].artefacto["seguridad"] == [*antes, "No se guarda el historial de búsquedas."]
    assert any(d.startswith("despliegue: no se pudo aplicar") for d in resultado.campos_descartados)
    assert orq.llamadas[0]["esquema"] == "respuesta_turno" and orq.llamadas[0]["agente"] == "constructor"


def test_aviso_de_cada_intento():
    proyecto, equipo, orq = _arquitectura()
    avisos = []
    orq.al_intentar = lambda n, total, esquema: avisos.append((n, total, esquema))
    equipo[Agente.CONSTRUCTOR].agregar("no es JSON", {"mensaje": "ok"})
    orq.turno("Hola")
    assert avisos == [(1, 3, "respuesta_turno"), (2, 3, "respuesta_turno")]


class _Limitado(ProveedorFalso):
    """Como el falso, pero registra el tope pedido y puede simular un corte por largo."""

    def __init__(self, cortar_primero=False):
        super().__init__()
        self.topes, self.cortar = [], cortar_primero

    def generar_json_limitado(self, sistema, mensajes, esquema, nombre, max_tokens):
        self.topes.append(max_tokens)
        return self.generar_json(sistema, mensajes, esquema, nombre)

    def generar_json(self, sistema, mensajes, esquema, nombre):
        if len(self.topes) < len(self.llamadas) + 1:
            self.topes.append(None)
        texto = super().generar_json(sistema, mensajes, esquema, nombre)
        self._anotar(fin="length" if self.cortar and len(self.llamadas) == 1 else "stop", tokens_salida=10)
        return texto


def test_el_tope_es_solo_para_el_primer_intento_de_un_turno():
    proyecto, _, _ = _arquitectura()
    ia = _Limitado()
    orq = Orquestador(proyecto, ia, max_tokens_turno=3000)
    ia.agregar("no es JSON", {"mensaje": "ok"})
    orq.turno("Hola")
    assert ia.topes == [3000, None]


def test_la_propuesta_no_tiene_tope_de_turno():
    proyecto, _, _ = _arquitectura()
    ia = _Limitado()
    orq = Orquestador(proyecto, ia, max_tokens_turno=3000)
    import pytest
    from ideator.orquestador import ErrorIdeator

    with pytest.raises(ErrorIdeator):  # el falso no trae artefacto: no importa el resultado, sí el tope
        orq.proponer()
    assert ia.topes == [None, None, None]


def test_si_se_corta_por_largo_se_pide_mas_corto_sin_reenviar_lo_cortado():
    proyecto, _, _ = _arquitectura()
    ia = _Limitado(cortar_primero=True)
    orq = Orquestador(proyecto, ia, max_tokens_turno=3000)
    ia.agregar('{"mensaje": "cortado', {"mensaje": "ok"})
    orq.turno("Hola")
    segunda = ia.llamadas[1]["mensajes"]
    assert "se cortó porque fue demasiado larga" in segunda[-1]["content"]
    assert not any(m["role"] == "assistant" and "cortado" in m["content"] for m in segunda)
    assert orq.llamadas[0]["fin"] == "length"


# --- LM Studio ------------------------------------------------------------------------------------------


def _lmstudio(manejador, **opciones) -> ProveedorLMStudio:
    return ProveedorLMStudio(url="http://lm:1234/v1", modelo="m", cliente=httpx.Client(transport=httpx.MockTransport(manejador)), **opciones)


def test_lmstudio_pide_sin_razonamiento_con_tope_y_mide():
    recibido = []

    def manejador(request):
        recibido.append(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"mensaje": "hola"}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 9000, "completion_tokens": 120},
        })

    proveedor = _lmstudio(manejador, max_tokens=8000)
    proveedor.generar_json_limitado("s", [{"role": "user", "content": "x"}], ESQUEMA, "r", 3000)
    assert recibido[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert recibido[0]["max_tokens"] == 3000
    medido = proveedor.ultima_llamada()
    assert medido["tokens_entrada"] == 9000 and medido["tokens_salida"] == 120 and medido["fin"] == "stop"
    assert medido["caracteres_razonamiento"] == 0
    proveedor.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert recibido[1]["max_tokens"] == 8000


def test_lmstudio_con_razonar_no_envia_el_parametro():
    recibido = []

    def manejador(request):
        recibido.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"mensaje": "x"}'}}]})

    _lmstudio(manejador, razonar=True).generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert "chat_template_kwargs" not in recibido[0]


def test_lmstudio_que_rechaza_el_parametro_sigue_sin_el():
    recibido = []

    def manejador(request):
        cuerpo = json.loads(request.content)
        recibido.append(cuerpo)
        if "chat_template_kwargs" in cuerpo:
            return httpx.Response(400, json={"error": "Unrecognized key: chat_template_kwargs"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"mensaje": "x"}'}}]})

    proveedor = _lmstudio(manejador)
    proveedor.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    proveedor.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert ["chat_template_kwargs" in c for c in recibido] == [True, False, False]


def test_lmstudio_detecta_que_el_modelo_razono(caplog):
    def manejador(request):
        return httpx.Response(200, json={"choices": [{"message": {
            "content": '{"mensaje": "x"}', "reasoning_content": "Primero pienso en el diseño..." * 20,
        }, "finish_reason": "stop"}]})

    proveedor = _lmstudio(manejador)
    with caplog.at_level("WARNING", logger="ideator.lmstudio"):
        proveedor.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert proveedor.ultima_llamada()["caracteres_razonamiento"] > 0
    assert "razonó" in caplog.text
