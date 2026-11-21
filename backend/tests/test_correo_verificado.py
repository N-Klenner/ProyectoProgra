"""T118: los correos de los clientes ya no se pueden obtener desde la página.

- Una invitación solo se ve y se acepta con el correo verificado (Google o código por correo).
- Entrar con Google a una cuenta con contraseña de correo NO verificado borra esa contraseña.
- En el Historial, solo el owner ve completos los correos de las personas invitadas.
- Límite de intentos en login y registro.
- En producción no se publica /docs.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import crear_app
from app.modelos import Usuario
from app.rutas.auditoria import enmascarar_email
from app.servicios import verificacion
from app.sso_google import DatosGoogle

from conftest import parametros


@pytest.fixture
def codigos(monkeypatch) -> dict[str, str]:
    """Captura el código que se enviaría por correo."""
    enviados: dict[str, str] = {}
    monkeypatch.setattr(verificacion, "_enviar_correo", lambda config, destino, codigo: enviados.__setitem__(destino, codigo))
    return enviados


def _invitar(owner, pid, email, rol="editor") -> dict:
    r = owner.post(f"/proyectos/{pid}/invitaciones", json={"email": email, "rol": rol})
    assert r.status_code == 201, r.text
    return r.json()


def test_quien_se_registra_con_un_correo_ajeno_no_ve_ni_acepta_la_invitacion(ana, proyecto, nuevo_cliente):
    invitacion = _invitar(ana, proyecto["id"], "victima@ejemplo.cl")
    atacante = nuevo_cliente("victima@ejemplo.cl", "X", verificado=False)
    assert atacante.usuario["email_verificado"] is False
    assert atacante.get("/invitaciones").json() == []
    r = atacante.post(f"/invitaciones/{invitacion['id']}/aceptar")
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "CORREO_NO_VERIFICADO"
    assert atacante.get(f"/proyectos/{proyecto['id']}/miembros").status_code == 403


def test_con_el_codigo_del_correo_se_verifica_y_acepta(ana, proyecto, nuevo_cliente, codigos):
    invitacion = _invitar(ana, proyecto["id"], "carla@ejemplo.cl")
    carla = nuevo_cliente("carla@ejemplo.cl", "Carla", verificado=False)
    assert carla.post("/auth/verificacion/enviar").status_code == 204
    codigo = codigos["carla@ejemplo.cl"]
    otro = "000000" if codigo != "000000" else "111111"
    r = carla.post("/auth/verificacion/confirmar", json={"codigo": otro})
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "CODIGO_INCORRECTO"
    r = carla.post("/auth/verificacion/confirmar", json={"codigo": codigo})
    assert r.status_code == 200 and r.json()["email_verificado"] is True
    assert [i["id"] for i in carla.get("/invitaciones").json()] == [invitacion["id"]]
    assert carla.post(f"/invitaciones/{invitacion['id']}/aceptar").status_code == 200
    assert carla.post("/auth/verificacion/enviar").json()["error"]["codigo"] == "CORREO_YA_VERIFICADO"


def test_el_codigo_se_guarda_con_hash_y_se_agota(app, nuevo_cliente, codigos):
    dani = nuevo_cliente("dani@ejemplo.cl", "Dani", verificado=False)
    dani.post("/auth/verificacion/enviar")
    codigo = codigos["dani@ejemplo.cl"]
    with app.state.fabrica_sesiones() as db:
        guardado = db.get(Usuario, uuid.UUID(dani.usuario["id"])).codigo_verificacion_hash
    assert guardado and codigo not in guardado
    malo = "000000" if codigo != "000000" else "111111"
    for _ in range(verificacion.MAX_INTENTOS_CODIGO):
        dani.post("/auth/verificacion/confirmar", json={"codigo": malo})
    r = dani.post("/auth/verificacion/confirmar", json={"codigo": codigo})
    assert r.json()["error"]["codigo"] == "CODIGO_AGOTADO"


def test_codigo_mal_formado_y_sin_pedir(nuevo_cliente):
    eli = nuevo_cliente("eli@ejemplo.cl", "Eli", verificado=False)
    assert eli.post("/auth/verificacion/confirmar", json={"codigo": "12ab"}).status_code == 422
    assert eli.post("/auth/verificacion/confirmar", json={"codigo": "123456"}).json()["error"]["codigo"] == "CODIGO_NO_SOLICITADO"


def _entrar_con_google(cliente, google, email, subject="g-1"):
    estado = parametros(cliente.get("/auth/google/login", follow_redirects=False).headers["location"])["state"]
    google.siguiente = DatosGoogle(subject=subject, email=email, email_verificado=True, nombre="Dueña")
    return cliente.get(f"/auth/google/callback?code=x&state={estado}", follow_redirects=False)


def test_google_borra_la_contrasena_que_puso_otro_antes_que_la_duena(nuevo_cliente, google):
    atacante = nuevo_cliente("duena@gmail.com", "X", password="clave-del-atacante", verificado=False)
    duena = nuevo_cliente()
    _entrar_con_google(duena, google, "duena@gmail.com")
    yo = duena.get("/auth/me").json()
    assert yo["id"] == atacante.usuario["id"]
    assert yo["tiene_password"] is False and yo["email_verificado"] is True
    # La sesión del atacante se cerró y su contraseña ya no sirve.
    assert atacante.get("/auth/me").status_code == 401
    r = TestClient(duena.app).post("/auth/login", json={"email": "duena@gmail.com", "password": "clave-del-atacante"})
    assert r.status_code == 401


def test_google_conserva_la_contrasena_si_el_correo_ya_estaba_verificado(ana, nuevo_cliente, google):
    cliente = nuevo_cliente()
    _entrar_con_google(cliente, google, "ana@ejemplo.cl")
    yo = cliente.get("/auth/me").json()
    assert yo["id"] == ana.usuario["id"] and yo["tiene_password"] is True
    assert ana.get("/auth/me").status_code == 200


def test_cuenta_nueva_con_google_queda_verificada(nuevo_cliente, google):
    cliente = nuevo_cliente()
    _entrar_con_google(cliente, google, "nuevo@gmail.com", subject="g-nuevo")
    assert cliente.get("/auth/me").json()["email_verificado"] is True


def test_historial_enmascara_correos_de_invitados_salvo_al_owner(ana, beto, proyecto):
    pid = proyecto["id"]
    invitacion = _invitar(ana, pid, "beto@ejemplo.cl", "viewer")
    beto.post(f"/invitaciones/{invitacion['id']}/aceptar")
    _invitar(ana, pid, "otra.persona@uai.cl")

    def correos(cliente):
        return [r["detalle"]["email"] for r in cliente.get(f"/proyectos/{pid}/auditoria").json() if "email" in r["detalle"]]

    assert "otra.persona@uai.cl" in correos(ana)
    assert "o***@uai.cl" in correos(beto) and "otra.persona@uai.cl" not in correos(beto)
    assert enmascarar_email("sin-arroba") == "***"


def test_limite_de_intentos_en_login(nuevo_cliente):
    nuevo_cliente("fer@ejemplo.cl", "Fer")
    cliente = nuevo_cliente()
    for _ in range(10):
        assert cliente.post("/auth/login", json={"email": "fer@ejemplo.cl", "password": "mala-clave"}).status_code == 401
    r = cliente.post("/auth/login", json={"email": "FER@ejemplo.cl", "password": "clave-segura-1"})
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "DEMASIADOS_INTENTOS"


def test_limite_de_registros_por_ip(nuevo_cliente):
    cliente = nuevo_cliente()
    for i in range(20):
        cliente.post("/auth/registro", json={"email": f"p{i}@ejemplo.cl", "nombre": "P", "password": "clave-segura-1"})
    r = cliente.post("/auth/registro", json={"email": "otra@ejemplo.cl", "nombre": "P", "password": "clave-segura-1"})
    assert r.status_code == 429
    # Otra IP (detrás de Vercel llega en X-Forwarded-For) no queda bloqueada.
    r = cliente.post(
        "/auth/registro", json={"email": "otra@ejemplo.cl", "nombre": "P", "password": "clave-segura-1"},
        headers={"X-Forwarded-For": "200.1.2.3, 10.0.0.1"},
    )
    assert r.status_code == 201


def test_produccion_sin_docs_y_sin_smtp_no_promete_codigo(config):
    prod = Config(**{**config.model_dump(), "ambiente": "produccion", "secret_key": "x" * 40, "cookie_segura": True})
    cliente = TestClient(crear_app(prod))
    assert cliente.get("/docs").status_code == 404
    assert cliente.get("/openapi.json").status_code == 404
    assert cliente.get("/auth/verificacion/disponible").json() == {"disponible": False}
    assert verificacion.envio_disponible(config) is True  # en desarrollo, el código va al registro de la API
