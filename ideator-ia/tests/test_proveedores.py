import json
import httpx
import pytest

from ideator.proveedores import ErrorProveedor
from ideator.proveedores.lmstudio import ProveedorLMStudio

ESQUEMA = {"type": "object", "properties": {"mensaje": {"type": "string"}}, "required": ["mensaje"]}


def _lmstudio(manejador, **opciones) -> ProveedorLMStudio:
    cliente = httpx.Client(transport=httpx.MockTransport(manejador))
    return ProveedorLMStudio(url="http://lm:1234/v1", cliente=cliente, **opciones)


def test_lmstudio_envia_json_schema_y_usa_el_modelo_cargado():
    recibido = {}

    def manejador(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "text-embedding-x"}, {"id": "qwen-14b"}]})
        recibido.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"mensaje": "hola"}'}}]})

    proveedor = _lmstudio(manejador)
    texto = proveedor.generar_json("sistema", [{"role": "user", "content": "hola"}], ESQUEMA, "respuesta_turno")
    assert json.loads(texto)["mensaje"] == "hola"
    assert recibido["model"] == "qwen-14b"
    assert recibido["messages"][0] == {"role": "system", "content": "sistema"}
    assert recibido["response_format"]["type"] == "json_schema"
    assert recibido["response_format"]["json_schema"]["schema"] == ESQUEMA


def test_lmstudio_sin_json_schema_pone_el_esquema_en_el_prompt():
    recibido = {}

    def manejador(request: httpx.Request) -> httpx.Response:
        recibido.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    proveedor = _lmstudio(manejador, modelo="m", usar_json_schema=False)
    proveedor.generar_json("sistema", [{"role": "user", "content": "x"}], ESQUEMA, "r")
    assert "response_format" not in recibido
    assert "JSON Schema" in recibido["messages"][0]["content"]


def test_lmstudio_apagado_da_un_error_claro():
    def manejador(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("rechazada", request=request)

    with pytest.raises(ErrorProveedor, match="LM Studio"):
        _lmstudio(manejador, modelo="m").generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


def test_lmstudio_sin_modelos_cargados():
    def manejador(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    with pytest.raises(ErrorProveedor, match="ningún modelo"):
        _lmstudio(manejador).generar_json("s", [{"role": "user", "content": "x"}], ESQUEMA, "r")


# Las pruebas del proveedor Claude están en test_proveedor_claude.py (T76).
