"""T169: una restricción «CHECK (...) texto» no debe dejar SQL inválido en el DDL (ensayo 3 Salud Familiar)."""
from ideator.exportar import _separar_sql_y_nota, ddl_sql
from ideator.esquemas.artefactos import ArtefactoDatos


def _datos(restricciones):
    return ArtefactoDatos.model_validate({
        "motor": "PostgreSQL 16",
        "entidades": [{
            "nombre": "perfil",
            "atributos": [
                {"nombre": "id", "tipo": "BIGINT", "pk": True, "nulo": False, "default": "IDENTITY"},
                {"nombre": "fecha_nacimiento", "tipo": "DATE", "nulo": False},
                {"nombre": "comuna", "tipo": "VARCHAR(80)"},
            ],
            "restricciones": restricciones,
        }],
    })


def test_check_con_nota_de_aplicacion_va_como_comentario():
    sql = ddl_sql(_datos(["CHECK (fecha_nacimiento <= CURRENT_DATE - INTERVAL '18 years') se valida en la aplicación"]))
    assert "se valida en la aplicación\n);" not in sql
    cuerpo = sql.split("CREATE TABLE perfil (")[1]
    assert "CHECK" not in cuerpo
    assert "-- Restricción (se valida en la aplicación): CHECK (fecha_nacimiento <= CURRENT_DATE - INTERVAL '18 years')" in sql


def test_check_con_otra_nota_queda_y_la_nota_va_aparte():
    sql = ddl_sql(_datos(["CHECK (comuna <> '') para no guardar comunas vacías"]))
    assert "  CHECK (comuna <> '')\n);" in sql
    assert "-- Restricción: para no guardar comunas vacías" in sql


def test_check_normal_no_cambia():
    sql = ddl_sql(_datos(["CHECK (comuna IN ('a', 'b (c)'))"]))
    assert "  CHECK (comuna IN ('a', 'b (c)'))\n);" in sql


def test_separar_respeta_parentesis_dentro_de_comillas_y_foreign_key():
    assert _separar_sql_y_nota("CHECK (x <> ')')") == ("CHECK (x <> ')')", "")
    fk = "FOREIGN KEY (a) REFERENCES b(id)"
    assert _separar_sql_y_nota(fk) == (fk, "")
