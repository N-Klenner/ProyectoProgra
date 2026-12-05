"""T168 (ensayo 3 Salud Familiar, 4-dic): la propuesta de la API por partes dejó POST /auth/sesion (EP-02) y
POST /auth/sesiones (EP-23), los dos para iniciar sesión."""
from ideator.orquestador.orquestador import clave_de_ruta


def test_singular_y_plural_son_la_misma_ruta():
    assert clave_de_ruta("/auth/sesion") == clave_de_ruta("/auth/sesiones")
    assert clave_de_ruta("/perfiles/{perfil_id}/examenes") == clave_de_ruta("/perfiles/{id}/examen/")


def test_rutas_distintas_siguen_distintas():
    assert clave_de_ruta("/perfiles/{perfil_id}/examenes") != clave_de_ruta("/perfiles/{perfil_id}/recetas")
    assert clave_de_ruta("/alertas") != clave_de_ruta("/alertas/{alerta_id}")
