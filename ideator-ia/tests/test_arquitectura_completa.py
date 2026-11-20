"""T78: arquitectura.md con stack, diseño de componentes, seguridad, compose completo, producción y riesgos."""

import yaml

from ideator.esquemas.artefactos import ArtefactoArquitectura
from ideator.esquemas.comunes import Etapa
from ideator.exportar import docker_compose, renderizar
from ideator.orquestador.compuertas import pendientes
from ideator.preparacion.preparacion import problemas_para_generar, vacios_estructurales


def test_campos_nuevos_son_pendientes_de_arquitectura(proyecto_completo):
    artefacto = proyecto_completo.etapas[Etapa.ARQUITECTURA].artefacto
    for campo in ("stack", "seguridad", "detalle_componentes"):
        artefacto[campo] = []
    textos = pendientes(proyecto_completo, Etapa.ARQUITECTURA)
    assert any("stack" in t for t in textos)
    assert any("seguridad" in t for t in textos)
    assert any("diseño interno" in t for t in textos)
    # Son datos de los documentos: impiden generar aunque el owner los marque
    problemas = problemas_para_generar(proyecto_completo, forzar=True, aceptados=textos)
    assert any("stack" in p for p in problemas)


def test_produccion_y_riesgos_son_solo_recomendados(proyecto_completo):
    vacios = [v for v in vacios_estructurales(proyecto_completo) if v.etapa == Etapa.ARQUITECTURA]
    recomendados = {v.descripcion for v in vacios if not v.requerido}
    assert any("despliegue_produccion" in d for d in recomendados)
    assert any("riesgos_tecnicos" in d for d in recomendados)
    assert not [v for v in vacios if v.requerido]


def test_servicio_propio_sin_health_check_se_recomienda(proyecto_completo):
    vacios = vacios_estructurales(proyecto_completo)
    assert any("«api» no define su health check" in v.descripcion and not v.requerido for v in vacios)
    assert not any("«db»" in v.descripcion for v in vacios)  # imagen pública: no se le pide


def test_compose_completo_y_valido():
    arq = ArtefactoArquitectura(
        despliegue=[
            {
                "nombre": "api", "imagen": "build backend/Dockerfile", "puertos": ["8000:8000"],
                "comando": 'uvicorn app.main:app --host "0.0.0.0"',
                "health_check": "curl -f http://localhost:8000/health", "depende_de": ["db"],
            },
            {"nombre": "db", "imagen": "postgres:16", "volumenes": ["datos:/var/lib/postgresql/data"],
             "health_check": "pg_isready -U ideator"},
        ]
    )
    texto = docker_compose(arq)
    assert "completar" not in texto
    compose = yaml.safe_load(texto)
    api = compose["services"]["api"]
    assert api["command"] == 'uvicorn app.main:app --host "0.0.0.0"'
    assert api["healthcheck"]["test"] == ["CMD-SHELL", "curl -f http://localhost:8000/health"]
    assert api["depends_on"] == {"db": {"condition": "service_healthy"}}
    assert compose["volumes"] == {"datos": {}}


def test_depends_on_simple_si_nadie_tiene_health_check():
    arq = ArtefactoArquitectura(despliegue=[{"nombre": "a", "imagen": "x", "depende_de": ["b"]}, {"nombre": "b", "imagen": "y"}])
    assert yaml.safe_load(docker_compose(arq))["services"]["a"]["depends_on"] == ["b"]


def test_plantilla_tiene_las_secciones_nuevas(proyecto_completo):
    artefacto = proyecto_completo.etapas[Etapa.ARQUITECTURA].artefacto
    artefacto["despliegue_produccion"] = ["Servidor Linux con Docker", "Caddy obtiene el certificado HTTPS"]
    artefacto["riesgos_tecnicos"] = ["Los sitios pueden cambiar: alertar en los logs"]
    texto = renderizar(proyecto_completo)["arquitectura.md"]
    for titulo in (
        "## 3. Stack tecnológico", "## 5. Diseño de los componentes", "### API",
        "## 6. Autenticación, autorización y seguridad", "## 7. Servicios y Docker Compose",
        "## 12. Despliegue a producción", "## 13. Riesgos técnicos",
    ):
        assert titulo in texto, titulo
    assert "| Backend | Python + FastAPI | 3.12 | SQLAlchemy 2 (ORM) |" in texto
    assert "- HTTPS con Caddy" in texto
    assert "1. Servidor Linux con Docker" in texto
    assert "completar comandos" not in texto


def test_plantilla_sin_produccion_ni_riesgos_lo_dice(proyecto_completo):
    texto = renderizar(proyecto_completo)["arquitectura.md"]
    assert "No se definió un despliegue a producción" in texto
    assert "No se identificaron riesgos técnicos." in texto
