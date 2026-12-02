"""T96: etapa Pruebas, agente de cada respuesta y pruebas.md a través de la API (IA simulada)."""

import copy
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config as ConfigAlembic
from sqlalchemy import create_engine, text

from app.modelos_ideator import Exportacion
from app.modelos import Base, ahora

from conftest import URL_PRUEBAS
from datos_ideator import PRUEBAS
from test_ideator import llevar_hasta, url

RAIZ = Path(__file__).resolve().parents[1]


def _caso(**cambios):
    base = {"id": "PR-09", "nombre": "x", "tipo": "unitaria", "clase": "normal", "origen": "RF-01",
            "cita": "Sugerencias desde 3 caracteres", "dado": "d", "cuando": "c", "entonces": "e"}
    return {**base, **cambios}


def test_pruebas_va_entre_frontend_y_arquitectura(ana, proyecto):
    tipos = [e["tipo"] for e in ana.get(url(proyecto, "/ideator")).json()["etapas"]]
    assert tipos == ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"]
    llevar_hasta(ana, proyecto, "frontend")
    resumen = ana.get(url(proyecto, "/ideator")).json()
    assert resumen["etapa_actual"] == "pruebas"
    assert [e["numero"] for e in resumen["etapas"] if e["tipo"] == "pruebas"] == [5]


def test_detalle_de_pruebas_trae_origen_y_cobertura(ana, proyecto):
    llevar_hasta(ana, proyecto, "frontend")
    artefacto = copy.deepcopy(PRUEBAS)
    artefacto["casos"].append(_caso(id="PR-08", cita="Ordena por precio"))
    version = ana.get(url(proyecto, "/etapas/pruebas")).json()["version"]
    r = ana.put(url(proyecto, "/etapas/pruebas/artefacto"), json={"artefacto": artefacto, "version": version})
    assert r.status_code == 200, r.text
    detalle = r.json()
    assert detalle["origen_pruebas"]["PR-01"] == {
        "verificado": True, "motivo": None, "tipo": "requisito", "nivel": "usuario", "titulo": "Buscar medicamentos",
    }
    assert detalle["origen_pruebas"]["PR-04"]["nivel"] == "diseño"
    assert detalle["origen_pruebas"]["PR-08"]["verificado"] is False
    assert detalle["origen_pruebas"]["PR-08"]["motivo"] == "la cita no aparece en RF-01"
    assert any(p.startswith("PR-08: la cita no aparece en RF-01") for p in detalle["pendientes"])
    rf01 = next(c for c in detalle["cobertura"] if c["id"] == "RF-01")
    assert rf01["pruebas"] == ["PR-01", "PR-02"] and rf01["con_borde"] is True
    assert rf01["criterios"] == [{"criterio": "Sugerencias desde 3 caracteres", "pruebas": ["PR-01", "PR-02"]}]
    assert rf01["resumen"] == ""  # T139: cubierto, con los dos lados del límite
    # Las demás etapas no traen esta información.
    otra = ana.get(url(proyecto, "/etapas/api")).json()
    assert otra["origen_pruebas"] == {} and otra["cobertura"] == []


def test_mensaje_en_pruebas_lo_responde_el_gestor_y_descarta_lo_inventado(app, ana, proyecto):
    llevar_hasta(ana, proyecto, "frontend")
    app.state.ia_falsa.agregar({
        "mensaje": "Agregué dos pruebas.",
        "cambios": [{"campo": "casos", "valor": [_caso(id="PR-01"), _caso(id="PR-02", origen="RF-07")]}],
    })
    r = ana.post(url(proyecto, "/etapas/pruebas/mensajes"), json={"contenido": "Agrega pruebas de la búsqueda"})
    assert r.status_code == 200, r.text
    turno = r.json()
    assert turno["agente"] == "pruebas"
    assert turno["campos_descartados"] == ["casos.PR-02: su origen RF-07 no existe en la especificación aprobada"]
    assert "Eres el Gestor de pruebas" in app.state.ia_falsa.llamadas[-1]["sistema"]
    mensajes = ana.get(url(proyecto, "/etapas/pruebas/mensajes")).json()
    assert [(m["rol"], m["agente"]) for m in mensajes] == [("usuario", None), ("asistente", "pruebas")]


def test_proponer_datos_lo_hace_el_constructor(app, ana, proyecto):
    llevar_hasta(ana, proyecto, "producto")
    from datos_ideator import DATOS

    app.state.ia_falsa.agregar({"mensaje": "Propuesta.", "artefacto": DATOS})
    r = ana.post(url(proyecto, "/etapas/datos/proponer"))
    assert r.status_code == 200, r.text
    assert r.json()["agente"] == "constructor"
    assert app.state.ia_falsa.llamadas[-1]["sistema"].startswith("Eres el Constructor")
    assert ana.get(url(proyecto, "/etapas/datos/mensajes")).json()[-1]["agente"] == "constructor"


def test_vista_previa_de_pruebas_md(ana, proyecto):
    llevar_hasta(ana, proyecto, "pruebas")
    r = ana.get(url(proyecto, "/vista-previa/pruebas.md"))
    assert r.status_code == 200
    assert "# Plan de pruebas: Comparador de Farmacias RM" in r.text and "### PR-06 · Sin conexión" in r.text


def test_exportacion_anterior_sin_pruebas_md(app, ana, proyecto):
    with app.state.fabrica_sesiones() as db:
        anterior = Exportacion(
            id=uuid.uuid4(), proyecto_id=uuid.UUID(proyecto["id"]), version_contenido=3,
            especificacion_md="# E", arquitectura_md="# A", creado_en=ahora(),
        )
        db.add(anterior)
        db.commit()
        ident = str(anterior.id)
    lista = ana.get(url(proyecto, "/exportaciones")).json()
    assert lista[0]["archivos"] == ["especificacion-producto.md", "arquitectura.md"]
    assert ana.get(url(proyecto, f"/exportaciones/{ident}/archivos/pruebas.md")).status_code == 404
    assert ana.get(url(proyecto, f"/exportaciones/{ident}/archivos/arquitectura.md")).text == "# A"


def _alembic(ruta: str) -> ConfigAlembic:
    config = ConfigAlembic(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "alembic"))
    config.set_main_option("sqlalchemy.url", ruta)
    return config


def test_migracion_0007_agrega_pruebas_a_los_proyectos_existentes(tmp_path):
    """Un proyecto que ya estaba en la Revisión pasa a la etapa Pruebas; uno en Datos la deja bloqueada.
    Corre en SQLite (archivo temporal) y, con TEST_DATABASE_URL, en PostgreSQL como en Docker."""
    postgres = URL_PRUEBAS.startswith("postgresql")
    ruta = URL_PRUEBAS if postgres else f"sqlite+pysqlite:///{tmp_path / 'datos.db'}"
    motor = create_engine(ruta)
    if postgres:
        Base.metadata.drop_all(motor)
        with motor.begin() as c:
            c.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    try:
        _migracion_0007(ruta, motor)
    finally:
        if postgres:
            command.downgrade(_alembic(ruta), "base")
            with motor.begin() as c:
                c.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
        motor.dispose()


def _migracion_0007(ruta, motor):
    command.upgrade(_alembic(ruta), "0006")
    usuario, avanzado, nuevo = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
    momento = "2026-11-01 10:00:00"
    with motor.begin() as c:
        c.execute(text(
            "INSERT INTO usuario (id, email, nombre, creado_en, sesion_version) VALUES (:u, 'a@b.cl', 'Ana', :m, 0)"
        ), {"u": usuario, "m": momento})
        for pid, actual, estados in (
            (avanzado, "revision", {"producto": "aprobada", "datos": "aprobada", "api": "aprobada", "frontend": "aprobada", "arquitectura": "aprobada", "revision": "en_curso"}),
            (nuevo, "datos", {"producto": "aprobada", "datos": "en_curso", "api": "bloqueada", "frontend": "bloqueada", "arquitectura": "bloqueada", "revision": "bloqueada"}),
        ):
            c.execute(text(
                "INSERT INTO proyecto (id, nombre, idea_inicial, creado_por, version, creado_en, actualizado_en) "
                "VALUES (:p, 'P', 'Idea', :u, 1, :m, :m)"
            ), {"p": pid, "u": usuario, "m": momento})
            c.execute(text(
                "INSERT INTO estado_ideator (proyecto_id, etapa_actual, version_contenido, preparacion_en_version, actualizado_en) "
                "VALUES (:p, :a, 9, 9, :m)"
            ), {"p": pid, "a": actual, "m": momento})
            for tipo, estado in estados.items():
                c.execute(text(
                    "INSERT INTO etapa (id, proyecto_id, tipo, estado, artefacto, version, actualizado_en) "
                    "VALUES (:i, :p, :t, :e, '{}', 1, :m)"
                ), {"i": uuid.uuid4().hex, "p": pid, "t": tipo, "e": estado, "m": momento})
    command.upgrade(_alembic(ruta), "head")
    with motor.connect() as c:
        def estados(pid):
            return dict(c.execute(text("SELECT tipo, estado FROM etapa WHERE proyecto_id = :p"), {"p": pid}).all())

        def actual(pid):
            return c.execute(text("SELECT etapa_actual, preparacion_en_version FROM estado_ideator WHERE proyecto_id = :p"), {"p": pid}).one()

        assert estados(avanzado)["pruebas"] == "en_curso"
        assert estados(avanzado)["arquitectura"] == "desactualizada" and estados(avanzado)["revision"] == "desactualizada"
        assert tuple(actual(avanzado)) == ("pruebas", None)
        assert estados(nuevo)["pruebas"] == "bloqueada" and tuple(actual(nuevo)) == ("datos", 9)
    command.downgrade(_alembic(ruta), "0006")
    with motor.connect() as c:
        assert "pruebas" not in dict(c.execute(text("SELECT tipo, estado FROM etapa WHERE proyecto_id = :p"), {"p": avanzado}).all())
        assert c.execute(text("SELECT etapa_actual FROM estado_ideator WHERE proyecto_id = :p"), {"p": avanzado}).scalar() == "arquitectura"
