"""T172: una columna VARCHAR(n) cuyos valores permitidos son más largos que n se amplía (ensayo 3, horario_toma.tipo)."""
from ideator.esquemas.artefactos import ArtefactoDatos, Entidad
from ideator.exportar import ddl_sql


def _entidad(tipo="VARCHAR(10)", descripcion="Valores: 'fijo_diario' o 'intervalo'.", restricciones=None):
    return Entidad(nombre="horario_toma", atributos=[
        {"nombre": "id", "tipo": "BIGINT", "pk": True, "nulo": False, "default": "IDENTITY"},
        {"nombre": "tipo", "tipo": tipo, "nulo": False, "descripcion": descripcion},
    ], restricciones=restricciones or [])


def _tipo(e):
    return [a for a in e.atributos if a.nombre == "tipo"][0].tipo


def test_amplia_el_largo_por_los_valores_de_la_descripcion():
    assert _tipo(_entidad()) == "VARCHAR(11)"


def test_amplia_el_largo_por_el_check_in():
    e = _entidad(descripcion=None, restricciones=["CHECK (tipo IN ('fijo_diario', 'intervalo'))"])
    assert _tipo(e) == "VARCHAR(11)"


def test_no_cambia_si_el_largo_alcanza():
    assert _tipo(_entidad(tipo="VARCHAR(20)")) == "VARCHAR(20)"
    assert _tipo(_entidad(descripcion="Texto libre con 'comillas' largas de verdad")) == "VARCHAR(10)"


def test_no_toca_otros_tipos():
    assert _tipo(_entidad(tipo="TEXT")) == "TEXT"


def test_el_ddl_sale_con_el_largo_corregido():
    datos = ArtefactoDatos(motor="PostgreSQL 16", entidades=[_entidad()])
    assert "tipo VARCHAR(11) NOT NULL" in ddl_sql(datos)
