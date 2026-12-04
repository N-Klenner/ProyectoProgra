"""T164 (ensayos Salud Familiar 04-12): el docker-compose de arquitectura.md necesitaba 4 arreglos a mano."""
import json
from pathlib import Path

import yaml

from ideator.esquemas.artefactos import ArtefactoArquitectura
from ideator.exportar import docker_compose

ARQ = ArtefactoArquitectura.model_validate(
    json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412b_arquitectura.json").read_text(encoding="utf-8"))
)


def _compose():
    return yaml.safe_load(docker_compose(ARQ))["services"]


def test_health_check_escapa_variables():
    assert "$$POSTGRES_USER" in _compose()["db"]["healthcheck"]["test"][1]


def test_proxy_que_exporta_la_web_se_construye_desde_la_raiz():
    assert _compose()["web"]["build"] == {"context": ".", "dockerfile": "proxy/Dockerfile"}
    assert _compose()["api"]["build"] == "backend/"


def test_valores_de_desarrollo():
    entorno = _compose()["web"]["environment"]
    assert entorno["EXPO_PUBLIC_API_URL"] == "${EXPO_PUBLIC_API_URL:-/api/v1}"
    assert entorno["DOMINIO_PUBLICO"] == "${DOMINIO_PUBLICO:-http://localhost}"
