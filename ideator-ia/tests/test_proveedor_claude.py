"""Proveedor Claude contra una API simulada que aplica las reglas vigentes (T76).

La API simulada rechaza con 400 lo mismo que la API real de Anthropic con claude-sonnet-5-5:
`temperature`/`top_p`/`top_k` (API 2026-10-21), `tool_choice` forzado ("tool" o "any"),
`thinking` desactivado y el prefill (último mensaje del asistente). Así, si alguien vuelve a
agregar uno de esos parámetros, estas pruebas fallan.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from ideator.config import cargar_config
from ideator.esquemas.comunes import Etapa
from ideator.orquestador import Orquestador
from ideator.proveedores import ErrorProveedor, esquema_para_llm
from ideator.proveedores.claude import ProveedorClaude, traducir_error
from ideator.esquemas.respuestas import RespuestaTurno

ESQUEMA = {"type": "object", "properties": {"mensaje": {"type": "string"}}, "required": ["mensaje"]}


def reglas_api_vigente(parametros: dict) -> str | None:
    """Motivo del 400 que daría la API real, o None si la solicitud es válida."""
    for campo in ("temperature", "top_p", "top_k"):
        if campo in parametros:
            return f"{campo}: Extra inputs are not permitted"
    eleccion = parametros.get("tool_choice") or {}
    if eleccion.get("type") in ("tool", "any"):
        return 'tool_choice: type "tool" and "any" are not supported for this model.'
    if (parametros.get("thinking") or {}).get("type") in ("disabled", "enabled"):
        return "thinking: this configuration is not supported for this model."
    if parametros["messages"][-1]["role"] != "user":
        return "This model does not support assistant message prefill."
    if not parametros.get("max_tokens"):
        return "max_tokens: Field required"
    esfuerzo = (parametros.get("output_config") or {}).get("effort")
    if esfuerzo is not None and esfuerzo not in ("low", "medium", "high", "xhigh", "max"):
        return "output_config.effort: invalid value"
    return None


class ErrorSimulado(Exception):
    """Imita anthropic.APIStatusError: status_code, message y body con el formato de la API."""

    def __init__(self, status_code: int, mensaje: str, tipo: str = "invalid_request_error") -> None:
        super().__init__(f"Error code: {status_code} - {mensaje}")
        self.status_code = status_code
        self.message = f"Error code: {status_code}"
        self.body = {"type": "error", "error": {"type": tipo, "message": mensaje}}


class MensajesSimulados:
    """Cliente simulado: aplica las reglas de la API y devuelve las respuestas en cola."""

    def __init__(self, *respuestas) -> None:
        self.respuestas = list(respuestas)
        self.llamadas: list[dict] = []

    def create(self, **parametros):
        self.llamadas.append(parametros)
        motivo = reglas_api_vigente(parametros)
        if motivo:
            raise ErrorSimulado(400, motivo)
        siguiente = self.respuestas.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente


def herramienta(nombre: str, entrada: dict, *, con_razonamiento: bool = True):
    bloques = []
    if con_razonamiento:  # los modelos vigentes piensan antes de responder; el bloque viene vacío
        bloques.append(SimpleNamespace(type="thinking", thinking="", signature="x"))
    bloques.append(SimpleNamespace(type="tool_use", id="toolu_1", name=nombre, input=entrada))
    return SimpleNamespace(content=bloques, stop_reason="tool_use")


def texto(contenido: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=contenido)], stop_reason=stop_reason)


def proveedor(*respuestas, **opciones) -> tuple[ProveedorClaude, MensajesSimulados]:
    mensajes = MensajesSimulados(*respuestas)
    return ProveedorClaude(api_key=None, cliente=SimpleNamespace(messages=mensajes), **opciones), mensajes


# --- La solicitud cumple las reglas de la API vigente ---------------------------------------


def test_solicitud_valida_para_la_api_vigente():
    claude, mensajes = proveedor(herramienta("respuesta_turno", {"mensaje": "hola"}))
    salida = claude.generar_json("sistema", [{"role": "user", "content": "x"}], ESQUEMA, "respuesta_turno")
    assert json.loads(salida) == {"mensaje": "hola"}
    enviado = mensajes.llamadas[0]
    assert enviado["model"] == "claude-sonnet-5-5"
    assert "temperature" not in enviado
    assert enviado["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert enviado["tools"][0]["name"] == "respuesta_turno"
    assert enviado["tools"][0]["input_schema"] == ESQUEMA  # mismo esquema fijo de antes
    assert enviado["max_tokens"] == 16000
    assert "thinking" not in enviado and "output_config" not in enviado
    assert enviado["system"].startswith("sistema")
    assert "`respuesta_turno`" in enviado["system"]  # se le pide usar la herramienta


def test_la_solicitud_anterior_a_t76_es_rechazada_por_la_api_simulada():
    """Reproduce el error original: temperature + tool_choice forzado daban 400 → 503 IA_NO_DISPONIBLE."""
    antigua = {
        "model": "claude-sonnet-5-5", "max_tokens": 8000, "system": "s",
        "messages": [{"role": "user", "content": "x"}],
        "tools": [{"name": "r", "input_schema": ESQUEMA}],
        "tool_choice": {"type": "tool", "name": "r"}, "temperature": 0.2,
    }
    assert reglas_api_vigente(antigua) is not None
    sin_temperatura = {k: v for k, v in antigua.items() if k != "temperature"}
    assert "tool_choice" in reglas_api_vigente(sin_temperatura)


def test_esfuerzo_opcional_va_en_output_config():
    claude, mensajes = proveedor(herramienta("r", {"mensaje": "ok"}), esfuerzo="medium")
    claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert mensajes.llamadas[0]["output_config"] == {"effort": "medium"}
    assert "esfuerzo medium" in claude.descripcion()


def test_esfuerzo_invalido_se_avisa_antes_de_llamar():
    with pytest.raises(ErrorProveedor, match="CLAUDE_ESFUERZO"):
        proveedor(esfuerzo="altisimo")


def test_sin_api_key_mensaje_claro():
    with pytest.raises(ErrorProveedor, match="ANTHROPIC_API_KEY"):
        ProveedorClaude(api_key=None)


# --- Respuestas ------------------------------------------------------------------------------


def test_si_claude_contesta_con_texto_se_devuelve_para_que_el_orquestador_lo_use():
    claude, _ = proveedor(texto('```json\n{"mensaje": "hola"}\n```'))
    assert "hola" in claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_respuesta_cortada_por_max_tokens_da_un_mensaje_claro():
    claude, _ = proveedor(texto('{"mensaje": "ho', stop_reason="max_tokens"))
    with pytest.raises(ErrorProveedor, match="CLAUDE_MAX_TOKENS"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_rechazo_de_seguridad_da_un_mensaje_claro():
    claude, _ = proveedor(SimpleNamespace(content=[], stop_reason="refusal"))
    with pytest.raises(ErrorProveedor, match="refusal"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_respuesta_vacia():
    claude, _ = proveedor(SimpleNamespace(content=[], stop_reason="end_turn"))
    with pytest.raises(ErrorProveedor, match="vacía"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


# --- Errores de la API con mensajes claros -----------------------------------------------------


@pytest.mark.parametrize(
    ("estado", "esperado"),
    [
        (400, "rechazó los parámetros"),
        (401, "API key de Claude no es válida"),
        (403, "no tiene permiso"),
        (404, "no existe o tu cuenta no tiene acceso"),
        (429, "límite de uso"),
        (529, "no está disponible ahora"),
    ],
)
def test_errores_http_traducidos(estado, esperado):
    claude, _ = proveedor(ErrorSimulado(estado, "detalle de la API"))
    with pytest.raises(ErrorProveedor, match=esperado):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_error_400_incluye_el_motivo_de_la_api():
    mensaje = traducir_error(ErrorSimulado(400, "tool_choice: not supported"), "claude-sonnet-5-5")
    assert "tool_choice: not supported" in mensaje and "claude-sonnet-5-5" in mensaje


def test_sdk_incompatible_typeerror():
    class SdkQueNoAcepta:
        def create(self, **_):
            raise TypeError("Messages.create() got an unexpected keyword argument 'tools'")

    claude = ProveedorClaude(api_key=None, cliente=SimpleNamespace(messages=SdkQueNoAcepta()))
    with pytest.raises(ErrorProveedor, match="Reconstruye la API"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


# --- Con el orquestador: esquema fijo y reintentos ------------------------------------------


def test_turno_completo_con_claude_simulado_y_reintento(proyecto):
    """Primer intento: texto sin JSON (no llamó la herramienta). Segundo: herramienta. El turno se aplica."""
    claude, mensajes = proveedor(
        texto("Claro, te ayudo con eso."),
        herramienta(
            "respuesta_turno",
            {"mensaje": "Registré el nombre.", "cambios": [
                {"campo": "nombre_producto", "respaldo": "Se llama Comparador", "valor": "Comparador"}
            ]},
        ),
    )
    resultado = Orquestador(proyecto, claude, max_reintentos=2).turno("Se llama Comparador")
    assert proyecto.artefacto(Etapa.PRODUCTO).nombre_producto == "Comparador"
    assert resultado.reintentos == 1
    # Todas las solicitudes, incluido el reintento, cumplen las reglas y terminan en "user".
    # T129: la tercera es la consulta corta de cobertura (la fila quedó vacía y faltan datos de Producto).
    assert len(mensajes.llamadas) == 3 and "consulta_cobertura" in str(mensajes.llamadas[2]["tools"])
    assert all(reglas_api_vigente(p) is None for p in mensajes.llamadas)
    assert mensajes.llamadas[1]["messages"][-1]["role"] == "user"
    assert mensajes.llamadas[0]["tools"][0]["input_schema"] == esquema_para_llm(RespuestaTurno)


def test_error_de_parametros_no_se_reintenta_y_no_cambia_el_proyecto(proyecto):
    claude, mensajes = proveedor(ErrorSimulado(400, "algo no soportado"))
    antes = proyecto.model_dump()
    with pytest.raises(ErrorProveedor, match="rechazó los parámetros"):
        Orquestador(proyecto, claude, max_reintentos=2).turno("Hola")
    assert len(mensajes.llamadas) == 1
    assert proyecto.model_dump() == antes


# --- Configuración -------------------------------------------------------------------------


def test_config_limpia_comillas_y_lee_las_variables_nuevas(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ' "sk-ant-prueba" ')
    monkeypatch.setenv("CLAUDE_MODELO", " claude-opus-5-5 ")
    monkeypatch.setenv("CLAUDE_MAX_TOKENS", "32000")
    monkeypatch.setenv("CLAUDE_ESFUERZO", "Medium")
    config = cargar_config()
    assert config.anthropic_api_key == "sk-ant-prueba"
    assert config.claude_modelo == "claude-opus-5-5"
    assert config.claude_max_tokens == 32000
    assert config.claude_esfuerzo == "medium"


def test_config_valores_por_defecto(monkeypatch):
    for variable in ("ANTHROPIC_API_KEY", "CLAUDE_MODELO", "CLAUDE_MAX_TOKENS", "CLAUDE_ESFUERZO"):
        monkeypatch.setenv(variable, "")
    config = cargar_config()
    assert config.anthropic_api_key is None
    assert config.claude_modelo == "claude-sonnet-5-5"
    assert config.claude_max_tokens == 16000
    assert config.claude_esfuerzo is None


# --- Con el SDK real de Anthropic y un servidor HTTP simulado (sin key real) -----------------


def _cliente_sdk_real(manejador):
    anthropic = pytest.importorskip("anthropic")
    httpx2 = pytest.importorskip("httpx2")
    return anthropic.Anthropic(
        api_key="sk-ant-prueba", max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(manejador)),
    )


def _respuesta_sse(httpx2, contenido, stop_reason="tool_use"):
    """T143: la llamada va con streaming; el servidor simulado responde con eventos SSE."""
    eventos = [("message_start", {"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}})]
    for i, bloque in enumerate(contenido):
        if bloque["type"] == "tool_use":
            inicio = {**bloque, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(bloque["input"])}
        elif bloque["type"] == "thinking":
            inicio = {"type": "thinking", "thinking": "", "signature": ""}
            delta = {"type": "signature_delta", "signature": bloque.get("signature", "")}
        else:
            inicio = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": bloque.get("text", "")}
        eventos += [
            ("content_block_start", {"type": "content_block_start", "index": i, "content_block": inicio}),
            ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": delta}),
            ("content_block_stop", {"type": "content_block_stop", "index": i}),
        ]
    eventos += [
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                           "usage": {"output_tokens": 5}}),
        ("message_stop", {"type": "message_stop"}),
    ]
    cuerpo = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in eventos)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=cuerpo.encode())


def _respuesta_api(httpx2, contenido, stop_reason="tool_use"):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
        "content": contenido, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    })


def test_sdk_real_solicitud_aceptada_por_el_servidor_simulado():
    httpx2 = pytest.importorskip("httpx2")
    recibido = {}

    def manejador(request):
        cuerpo = json.loads(request.content)
        recibido.update(cuerpo, version=request.headers.get("anthropic-version"))
        motivo = reglas_api_vigente(cuerpo)
        if motivo:
            return httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": motivo}})
        responder = _respuesta_sse if cuerpo.get("stream") else _respuesta_api
        return responder(httpx2, [
            {"type": "thinking", "thinking": "", "signature": "abc"},
            {"type": "tool_use", "id": "toolu_1", "name": "saludo", "input": {"saludo": "hola", "numero": 3}},
        ])

    claude = ProveedorClaude(api_key=None, cliente=_cliente_sdk_real(manejador))
    salida = claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "saludo")
    assert json.loads(salida) == {"saludo": "hola", "numero": 3}
    assert recibido["model"] == "claude-sonnet-5-5" and "temperature" not in recibido
    assert recibido["version"]  # el SDK manda su versión de la API (2026-10-21 en anthropic 2.x)


def test_sdk_real_400_del_servidor_llega_como_mensaje_claro():
    httpx2 = pytest.importorskip("httpx2")

    def manejador(request):
        return httpx2.Response(400, json={"type": "error", "error": {
            "type": "invalid_request_error", "message": "messages.0.content: field required"}})

    claude = ProveedorClaude(api_key=None, cliente=_cliente_sdk_real(manejador))
    with pytest.raises(ErrorProveedor, match=r"rechazó los parámetros.*messages\.0\.content: field required"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_sdk_real_404_modelo_inexistente():
    httpx2 = pytest.importorskip("httpx2")

    def manejador(request):
        return httpx2.Response(404, json={"type": "error", "error": {"type": "not_found_error", "message": "model: x"}})

    claude = ProveedorClaude(api_key=None, modelo="claude-sonnet-5-5-20260101", cliente=_cliente_sdk_real(manejador))
    with pytest.raises(ErrorProveedor, match="no existe"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_sdk_real_2x_ya_no_acepta_temperature():
    """Documenta la causa: con anthropic 2.x, pasar temperature falla en el propio SDK (TypeError)."""
    anthropic = pytest.importorskip("anthropic")
    if int(anthropic.__version__.split(".")[0]) < 2:
        pytest.skip("solo aplica a anthropic 2.x")
    cliente = _cliente_sdk_real(lambda request: None)
    with pytest.raises(TypeError, match="temperature"):
        cliente.messages.create(model="m", max_tokens=1, messages=[{"role": "user", "content": "x"}], temperature=0.2)


def test_t143_la_llamada_va_con_streaming():
    """T143: sin streaming el SDK no deja pedir respuestas largas (la propuesta de la API se cortaba en 32000)."""
    httpx2 = pytest.importorskip("httpx2")
    recibido = {}

    def manejador(request):
        recibido.update(json.loads(request.content))
        return _respuesta_sse(httpx2, [{"type": "tool_use", "id": "t", "name": "r", "input": {"saludo": "a", "numero": 1}}])

    claude = ProveedorClaude(api_key=None, max_tokens=64000, cliente=_cliente_sdk_real(manejador))
    assert json.loads(claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")) == {"saludo": "a", "numero": 1}
    assert recibido["stream"] is True and recibido["max_tokens"] == 64000


def test_t143_cortada_por_max_tokens_sugiere_pedir_por_partes():
    claude, _ = proveedor(texto('{"mensaje": "ho', stop_reason="max_tokens"))
    with pytest.raises(ErrorProveedor, match="por partes"):
        claude.generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")
