from datetime import timedelta

from app.seguridad import COOKIE_SESION, crear_token, hashear_password, leer_token_sesion, verificar_password


def test_hash_de_password_no_guarda_el_texto_plano():
    hash_ = hashear_password("clave-segura-1")
    assert "clave-segura-1" not in hash_
    assert verificar_password(hash_, "clave-segura-1")
    assert not verificar_password(hash_, "otra-clave")
    assert not verificar_password(None, "clave-segura-1")  # cuenta solo con SSO


def test_token_de_sesion_expirado_o_de_otro_tipo_se_rechaza(config):
    expirado = crear_token({"sub": "x", "tipo": "sesion"}, config, timedelta(seconds=-1))
    assert leer_token_sesion(expirado, config) is None
    otro_tipo = crear_token({"sub": "x", "tipo": "oauth"}, config, timedelta(minutes=5))
    assert leer_token_sesion(otro_tipo, config) is None
    assert leer_token_sesion("basura", config) is None


def test_registro_inicia_sesion_y_normaliza_email(nuevo_cliente):
    cliente = nuevo_cliente()
    r = cliente.post("/auth/registro", json={"email": "Ana@Ejemplo.CL ", "nombre": " Ana ", "password": "clave-segura-1"})
    assert r.status_code == 201
    assert r.json()["email"] == "ana@ejemplo.cl"
    assert r.json()["nombre"] == "Ana"
    assert r.json()["tiene_password"] is True
    assert "password_hash" not in r.json()
    cookie = r.headers["set-cookie"]
    assert COOKIE_SESION in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert cliente.get("/auth/me").json()["email"] == "ana@ejemplo.cl"


def test_registro_con_email_repetido_es_409(ana, nuevo_cliente):
    r = nuevo_cliente().post("/auth/registro", json={"email": "ANA@ejemplo.cl", "nombre": "Otra", "password": "clave-segura-2"})
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "EMAIL_EN_USO"


def test_registro_con_datos_invalidos_es_422(nuevo_cliente):
    r = nuevo_cliente().post("/auth/registro", json={"email": "no-es-email", "nombre": "", "password": "corta"})
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["codigo"] == "DATOS_INVALIDOS"
    assert {d["campo"] for d in error["detalles"]} == {"email", "nombre", "password"}


def test_login_correcto_e_incorrecto(ana, nuevo_cliente):
    cliente = nuevo_cliente()
    malo = cliente.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "equivocada"})
    no_existe = cliente.post("/auth/login", json={"email": "nadie@ejemplo.cl", "password": "equivocada"})
    assert malo.status_code == no_existe.status_code == 401
    assert malo.json() == no_existe.json()  # no revela si el email existe
    assert cliente.post("/auth/login", json={"email": "ana@ejemplo.cl", "password": "clave-segura-1"}).status_code == 200
    assert cliente.get("/auth/me").status_code == 200


def test_sin_sesion_es_401_y_logout_cierra_la_sesion(ana, nuevo_cliente):
    r = nuevo_cliente().get("/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "NO_AUTENTICADO"
    assert ana.post("/auth/logout").status_code == 204
    assert ana.get("/auth/me").status_code == 401


def test_sesion_con_token_alterado_es_401(ana, nuevo_cliente):
    cliente = nuevo_cliente()
    cliente.cookies.set(COOKIE_SESION, ana.cookies[COOKIE_SESION] + "x")
    r = cliente.get("/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "SESION_INVALIDA"


def test_bearer_token_tambien_funciona(ana, nuevo_cliente):
    token = ana.cookies[COOKIE_SESION]
    r = nuevo_cliente().get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


def test_health(nuevo_cliente):
    assert nuevo_cliente().get("/health").json() == {"estado": "ok", "base_datos": "ok"}


def test_ruta_inexistente_usa_el_formato_de_error(nuevo_cliente):
    r = nuevo_cliente().get("/no-existe")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "RUTA_NO_ENCONTRADA"
