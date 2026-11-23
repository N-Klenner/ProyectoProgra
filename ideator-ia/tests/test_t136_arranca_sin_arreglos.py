"""T136: que los .md finales lleven a un programa que arranca sin arreglos.

Caso real (22-11, TaskFlow AI con Qwen): la API quedó con 1 endpoint para 16 requisitos y 9 pantallas, las
pantallas usaban endpoints inexistentes, el compose tenía imágenes que no existen, un servicio con espacios
en el nombre, dos servicios en el puerto 80 y una conexión a la base con otro host, usuario y clave. Además,
`env_file: .env` hacía fallar `docker compose up` en cualquier clon limpio.
"""

from __future__ import annotations

import copy
import re

import yaml

from conftest import API, ARQUITECTURA, completar_hasta
from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoArquitectura
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.respuestas import Cambio
from ideator.exportar import docker_compose, renderizar
from ideator.numeracion import sin_numeracion
from ideator.orquestador.coherencia import problemas_arranque, problemas_rutas
from ideator.orquestador.compuertas import no_se_aceptan_a_mano
from ideator.orquestador.consistencia import verificar_etapa
from ideator.orquestador.conservar import mantener_lo_definido
from ideator.preparacion.preparacion import problemas_para_generar

TASKFLOW = {
    "despliegue": [
        {"nombre": "api-service", "imagen": "taskflow-api:latest", "puertos": ["8000:8000"],
         "comando": "uvicorn app.main:app --host 0.0.0.0 --port 8000"},
        {"nombre": "db-service", "imagen": "postgres:16", "puertos": ["5432:5432"],
         "volumenes": ["postgres_data:/var/lib/postgresql/data"]},
        {"nombre": "web-service (opcional para servir frontend)", "imagen": "nginx:alpine", "puertos": ["80:80"]},
        {"nombre": "frontend-service", "imagen": "taskflow-frontend:latest", "puertos": ["80:80"]},
    ],
    "variables_entorno": [
        {"nombre": "DATABASE_URL", "servicio": "db-service", "ejemplo": "postgresql://user:password@postgres:5432/taskflow_db"},
        {"nombre": "POSTGRES_PASSWORD", "servicio": "db-service", "ejemplo": "admin123"},
    ],
}


def _textos(hallazgos, severidad="error"):
    return [t for s, t in hallazgos if s == severidad]


def test_el_compose_de_taskflow_no_pasa():
    errores = _textos(problemas_arranque(ArtefactoArquitectura.model_validate(TASKFLOW), "TaskFlow AI"))
    assert any("no tiene un nombre válido" in e and "opcional" in e for e in errores)
    assert any("taskflow-api:latest" in e and "build" in e for e in errores)
    assert any("taskflow-frontend:latest" in e for e in errores)
    assert any("mismo puerto 80" in e for e in errores)
    assert any("se conecta a «postgres»" in e and "db-service" in e for e in errores)


def test_la_conexion_tiene_que_calzar_con_la_base():
    ar = ArtefactoArquitectura.model_validate({
        "despliegue": [
            {"nombre": "api", "imagen": "build api", "depende_de": ["db"]},
            {"nombre": "db", "imagen": "postgres:16"},
        ],
        "variables_entorno": [
            {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql+psycopg://user:otra@db:5432/tareas"},
            {"nombre": "POSTGRES_USER", "servicio": "db", "ejemplo": "app"},
            {"nombre": "POSTGRES_PASSWORD", "servicio": "db", "ejemplo": "clave"},
        ],
    })
    errores = _textos(problemas_arranque(ar))
    assert len(errores) == 1
    assert "usuario «user»" in errores[0] and "contraseña" in errores[0] and "base «tareas»" in errores[0]


def test_localhost_dentro_de_un_contenedor_se_explica():
    ar = ArtefactoArquitectura.model_validate({
        "despliegue": [{"nombre": "api", "imagen": "build api"}, {"nombre": "db", "imagen": "postgres:16"}],
        "variables_entorno": [{"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql://app:x@localhost/app"}],
    })
    assert any("mismo contenedor" in e for e in _textos(problemas_arranque(ar)))


def test_un_compose_bien_armado_no_tiene_errores():
    ar = ArtefactoArquitectura.model_validate({
        "despliegue": [
            {"nombre": "db", "imagen": "postgres:16"},
            {"nombre": "api", "imagen": "build api", "puertos": ["8000 (interno)"], "depende_de": ["db"]},
            {"nombre": "web", "imagen": "build web", "puertos": ["8080:80"], "depende_de": ["api"]},
            {"nombre": "cache", "imagen": "bitnami/redis:7.2"},
        ],
        "variables_entorno": [
            {"nombre": "POSTGRES_USER", "servicio": "db", "ejemplo": "app"},
            {"nombre": "POSTGRES_PASSWORD", "servicio": "db", "ejemplo": "cambiar"},
            {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql+psycopg://app:cambiar@db:5432/app"},
        ],
    })
    assert problemas_arranque(ar, "Agenda del taller") == []


def test_una_imagen_desconocida_que_no_es_del_proyecto_solo_advierte():
    ar = ArtefactoArquitectura.model_validate({"despliegue": [{"nombre": "colas", "imagen": "beanstalkd:1.13"}]})
    assert [s for s, _ in problemas_arranque(ar, "Agenda")] == ["advertencia"]


def test_rutas_sin_su_carpeta():
    planas = ArtefactoArquitectura.model_validate({"estructura_repositorio": [
        {"ruta": r} for r in ["README.md", "frontend/", "package.json", "vite.config.ts", "backend/", "main.py", "Dockerfile"]
    ]})
    assert _textos(problemas_rutas(planas))
    completas = ArtefactoArquitectura.model_validate({"estructura_repositorio": [
        {"ruta": r} for r in ["README.md", "frontend/", "frontend/package.json", "backend/", "backend/main.py", "backend/Dockerfile"]
    ]})
    assert problemas_rutas(completas) == []


# ---------------------------------------------------------------------------
# API incompleta
# ---------------------------------------------------------------------------


def _con_api(proyecto, api: dict):
    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    proyecto.guardar_artefacto(Etapa.API, ArtefactoApi.model_validate(api).model_dump(mode="json"), "prueba")
    return proyecto


def _producto_con_requisitos(proyecto, n):
    producto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    base = producto["requisitos_funcionales"][0]
    producto["requisitos_funcionales"] = [dict(base, id=f"RF-{i:02d}") for i in range(1, n + 1)]


def test_una_api_que_cubre_pocos_requisitos_es_un_error(proyecto):
    api = copy.deepcopy(API)
    api["endpoints"] = api["endpoints"][:1]
    _con_api(proyecto, api)
    _producto_con_requisitos(proyecto, 6)
    errores = [p.descripcion for p in verificar_etapa(proyecto, Etapa.API) if p.severidad == "error"]
    assert any("La API cubre solo" in e for e in errores)


def test_sin_endpoint_para_iniciar_sesion_es_un_error(proyecto):
    api = copy.deepcopy(API)
    for ep in api["endpoints"]:
        ep["requiere_autenticacion"] = True
        ep.setdefault("respuestas", []).append({"codigo": 401, "cuando": "Sin sesión"})
    api["convenciones"]["autenticacion"] = "JWT en el encabezado Authorization"
    _con_api(proyecto, api)
    errores = [p.descripcion for p in verificar_etapa(proyecto, Etapa.API) if p.severidad == "error"]
    assert any("ninguno permite iniciar sesión" in e for e in errores)
    api["convenciones"]["autenticacion"] = "Inicio de sesión con Google (OAuth)"
    _con_api(proyecto, api)
    errores = [p.descripcion for p in verificar_etapa(proyecto, Etapa.API) if p.severidad == "error"]
    assert not any("ninguno permite iniciar sesión" in e for e in errores)


def test_los_errores_de_consistencia_no_se_dan_por_cumplidos_a_mano(proyecto):
    api = copy.deepcopy(API)
    api["endpoints"] = api["endpoints"][:1]  # PANT-02 sigue usando EP-02
    _con_api(proyecto, api)
    proyecto.etapa_actual = Etapa.REVISION
    errores = [p.descripcion for p in verificar_etapa(proyecto, Etapa.FRONTEND) if p.severidad == "error"]
    assert any("EP-02" in e for e in errores)
    assert set(errores) <= no_se_aceptan_a_mano(proyecto, Etapa.FRONTEND)
    problemas = problemas_para_generar(proyecto, forzar=True, aceptados=errores)
    assert any("EP-02" in p for p in problemas)


# ---------------------------------------------------------------------------
# Lo ya definido en las etapas técnicas no se pierde
# ---------------------------------------------------------------------------


ENDPOINTS = [
    {"id": f"EP-0{i}", "metodo": "GET", "ruta": f"/r{i}", "descripcion": f"Ruta {i}"} for i in range(1, 4)
]


def test_un_endpoint_que_la_ia_no_reenvio_se_mantiene():
    cambios = [Cambio(campo="endpoints", valor=[dict(ENDPOINTS[2], descripcion="Ruta 3 corregida")])]
    salida, avisos = mantener_lo_definido({"endpoints": ENDPOINTS}, cambios, "Ajusta la ruta 3", solo_con_clave=True)
    # T137: lo que ya estaba conserva su lugar (antes quedaba primero el reenviado).
    assert [e["id"] for e in salida[0].valor] == ["EP-01", "EP-02", "EP-03"]
    assert salida[0].valor[2]["descripcion"] == "Ruta 3 corregida"
    assert len(avisos) == 2


def test_si_se_pide_quitar_un_endpoint_se_quita():
    cambios = [Cambio(campo="endpoints", valor=ENDPOINTS[:2])]
    salida, avisos = mantener_lo_definido({"endpoints": ENDPOINTS}, cambios, "Quita EP-03", solo_con_clave=True)
    assert len(salida[0].valor) == 2 and avisos == []


def test_en_las_etapas_tecnicas_las_listas_de_textos_se_reescriben():
    cambios = [Cambio(campo="seguridad", valor=["HTTPS obligatorio"])]
    salida, avisos = mantener_lo_definido({"seguridad": ["HTTPS", "CORS"]}, cambios, None, solo_con_clave=True)
    assert salida[0].valor == ["HTTPS obligatorio"] and avisos == []


def test_en_un_turno_de_la_api_el_endpoint_olvidado_sigue(orquestador, proyecto, falso):
    completar_hasta(proyecto, Etapa.FRONTEND)
    proyecto.etapa_actual = Etapa.API
    from ideator.esquemas.comunes import EstadoEtapa
    proyecto.etapas[Etapa.API].estado = EstadoEtapa.EN_CURSO
    antes = [e["id"] for e in proyecto.etapas[Etapa.API].artefacto["endpoints"]]
    nuevo = dict(proyecto.etapas[Etapa.API].artefacto["endpoints"][0], descripcion="Sugerencias mejoradas")
    falso.agregar({"mensaje": "Ajusté EP-01.", "cambios": [{"campo": "endpoints", "valor": [nuevo]}]})
    orquestador.turno("Mejora la descripción de las sugerencias")
    despues = [e["id"] for e in proyecto.etapas[Etapa.API].artefacto["endpoints"]]
    assert sorted(despues) == sorted(antes)


# ---------------------------------------------------------------------------
# Documentos: arranca en un clon limpio y dice cómo comprobarlo
# ---------------------------------------------------------------------------


def _web_monolito(proyecto):
    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    ar = copy.deepcopy(ARQUITECTURA)
    ar["despliegue"] = [
        {"nombre": "db", "imagen": "postgres:16", "volumenes": ["datos:/var/lib/postgresql/data"],
         "health_check": "pg_isready -U app"},
        {"nombre": "api", "imagen": "build api", "puertos": ["8000 (interno)"], "depende_de": ["db"],
         "health_check": "python -c \"import urllib.request;urllib.request.urlopen('http://localhost:8000/api/v1/salud')\""},
        {"nombre": "web", "imagen": "build web", "puertos": ["8080:80"], "depende_de": ["api"]},
    ]
    ar["variables_entorno"] = [
        {"nombre": "POSTGRES_USER", "servicio": "db", "ejemplo": "app"},
        {"nombre": "POSTGRES_PASSWORD", "servicio": "db", "ejemplo": "cambiar"},
        {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql+psycopg://app:cambiar@db:5432/app"},
        {"nombre": "SECRETO", "servicio": "api", "ejemplo": "a$b"},
    ]
    proyecto.guardar_artefacto(Etapa.ARQUITECTURA, ArtefactoArquitectura.model_validate(ar).model_dump(mode="json"), "prueba")
    proyecto.etapas[Etapa.API].artefacto["convenciones"]["ruta_base"] = "/api/v1"
    pruebas = proyecto.etapas[Etapa.PRUEBAS].artefacto
    pruebas["datos_prueba"].append({
        "nombre": "personal_de_ejemplo", "entidad": "personal", "proposito": "pruebas",
        "registros": '[{"id": 1, "usuario": "pedro", "clave_hash": "$argon2id$ejemplo"}, {"id": 2, "usuario": "juan", "clave_hash": "x"}]',
    })
    return proyecto


def test_el_compose_arranca_sin_env_y_trae_los_valores_de_desarrollo(proyecto):
    _web_monolito(proyecto)
    texto = docker_compose(ArtefactoArquitectura.model_validate(proyecto.etapas[Etapa.ARQUITECTURA].artefacto))
    compose = yaml.safe_load(texto)
    assert compose["services"]["db"]["env_file"] == [{"path": ".env", "required": False}]
    assert compose["services"]["db"]["environment"]["POSTGRES_PASSWORD"] == "${POSTGRES_PASSWORD:-cambiar}"
    assert "DATABASE_URL" not in compose["services"]["db"]["environment"]
    assert compose["services"]["api"]["environment"]["SECRETO"] == "${SECRETO:-a$$b}"
    assert "environment" not in compose["services"]["web"]


def test_arquitectura_trae_la_puesta_en_marcha(proyecto):
    _web_monolito(proyecto)
    documento = renderizar(proyecto)["arquitectura.md"]
    assert "## 14. Puesta en marcha y prueba mínima" in documento
    assert "se cumple la sección 14" in documento
    assert "`http://localhost:8080/api/v1/salud` responde 200" in documento
    assert "reenvía `/api/v1/` a `http://api:8000`" in documento
    assert "`pedro`, `juan` y la contraseña `demo1234`" in documento or "`pedro`, `juan`" in documento
    assert re.search(r"^   1\. ", documento, re.MULTILINE)  # el recorrido principal, paso a paso


def test_pruebas_dice_con_que_contrasena_se_entra(proyecto):
    _web_monolito(proyecto)
    documento = renderizar(proyecto)["pruebas.md"]
    assert "`clave_hash` es un marcador" in documento and "`demo1234`" in documento


def test_pasos_repetidos_y_numeracion_doble():
    pasos = [
        "1. 1. Construir imágenes.", "2. 2. Subir imágenes.",
        "3. 1. Construir imágenes.\n2. Subir imágenes.\n3. Respaldo diario con pg_dump.",
    ]
    assert sin_numeracion(pasos) == ["Construir imágenes.", "Subir imágenes.", "Respaldo diario con pg_dump."]
