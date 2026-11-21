"""Fixtures de prueba.

Por defecto las pruebas usan SQLite en memoria. Para correrlas contra PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://ideator:ideator@localhost:5432/ideator_test pytest
"""

from __future__ import annotations

import os
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from ideator.proveedores import ProveedorFalso

from app.config import Config
from app.main import crear_app
from app.modelos import Base, Usuario
from app.servicios.estado_ideator import ContextoIA
from app.sso_google import DatosGoogle, ErrorSSO

URL_PRUEBAS = os.getenv("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
FRONT = "http://front.test"


class GoogleFalso:
    """Reemplaza a Google: devuelve los datos configurados en `siguiente` o falla con ErrorSSO."""

    def __init__(self) -> None:
        self.siguiente: DatosGoogle | None = None
        self.recibido: dict = {}

    def url_autorizacion(self, state: str, nonce: str, code_challenge: str) -> str:
        return f"https://google.test/auth?state={state}&nonce={nonce}&code_challenge={code_challenge}"

    def intercambiar_codigo(self, code: str, code_verifier: str, nonce: str) -> DatosGoogle:
        self.recibido = {"code": code, "verifier": code_verifier, "nonce": nonce}
        if self.siguiente is None:
            raise ErrorSSO("código rechazado")
        return self.siguiente


@pytest.fixture
def config() -> Config:
    return Config(
        _env_file=None,
        database_url=URL_PRUEBAS,
        secret_key="clave-de-pruebas-suficientemente-larga-123",
        frontend_url=FRONT,
        google_client_id=None,
    )


@pytest.fixture
def app(config):
    aplicacion = crear_app(config)
    motor = aplicacion.state.motor
    Base.metadata.drop_all(motor)
    Base.metadata.create_all(motor)
    aplicacion.state.proveedor_google = GoogleFalso()
    # IA falsa: cada prueba encola las respuestas JSON que "devolvería" el modelo
    ia_falsa = ProveedorFalso()
    aplicacion.state.ia_falsa = ia_falsa
    aplicacion.state.contexto_ia = ContextoIA(
        obtener_proveedor=lambda: ia_falsa, max_reintentos=2, historial_turnos=8, bloqueo_segundos=60
    )
    yield aplicacion
    Base.metadata.drop_all(motor)
    motor.dispose()


@pytest.fixture
def google(app) -> GoogleFalso:
    return app.state.proveedor_google


@pytest.fixture
def ia(app) -> ProveedorFalso:
    return app.state.ia_falsa


@pytest.fixture
def nuevo_cliente(app):
    """Crea clientes independientes (cada uno con sus cookies), opcionalmente ya registrados."""

    def crear(
        email: str | None = None, nombre: str = "Persona", password: str = "clave-segura-1", verificado: bool = True
    ) -> TestClient:
        """T118: por defecto la cuenta queda con el correo verificado (como si hubiera confirmado el código),
        para que pueda aceptar invitaciones. Con verificado=False queda como recién registrada."""
        cliente = TestClient(app)
        if email:
            r = cliente.post("/auth/registro", json={"email": email, "nombre": nombre, "password": password})
            assert r.status_code == 201, r.text
            if verificado:
                with app.state.fabrica_sesiones() as db:
                    db.get(Usuario, uuid.UUID(r.json()["id"])).email_verificado = True
                    db.commit()
                r = cliente.get("/auth/me")
            cliente.usuario = r.json()
        return cliente

    return crear


@pytest.fixture
def ana(nuevo_cliente):
    return nuevo_cliente("ana@ejemplo.cl", "Ana")


@pytest.fixture
def beto(nuevo_cliente):
    return nuevo_cliente("beto@ejemplo.cl", "Beto")


@pytest.fixture
def proyecto(ana) -> dict:
    r = ana.post("/proyectos", json={"nombre": "Farmacias", "idea_inicial": "Comparar precios de farmacias"})
    assert r.status_code == 201, r.text
    return r.json()


def agregar_miembro(owner: TestClient, invitado: TestClient, proyecto_id: str, rol: str) -> None:
    r = owner.post(f"/proyectos/{proyecto_id}/invitaciones", json={"email": invitado.usuario["email"], "rol": rol})
    assert r.status_code == 201, r.text
    r = invitado.post(f"/invitaciones/{r.json()['id']}/aceptar")
    assert r.status_code == 200, r.text


def parametros(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
