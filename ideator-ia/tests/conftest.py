"""Datos de prueba: un proyecto completo (comparador de farmacias, del ensayo manual)."""

from __future__ import annotations

import pytest

from ideator.esquemas.comunes import EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.proveedores import ProveedorFalso

PRODUCTO = {
    "nombre_producto": "Comparador de Farmacias RM",
    "resumen": "App Android que muestra sucursales cercanas con stock y precio de un medicamento.",
    "problema": "Comprar un medicamento obliga a revisar varias farmacias.",
    "contexto": "Región Metropolitana de Chile.",
    "usuarios": [{"id": "U-01", "nombre": "Persona", "descripcion": "Anónima, sin cuenta", "objetivos": ["Encontrar la sucursal más barata"]}],
    "resultados_esperados": [{"criterio": "Rapidez", "meta": "Menos de 2 minutos"}],
    "plataformas": ["Android"],
    "mvp_incluye": ["Búsqueda por nombre", "Lista de sucursales con stock"],
    "mvp_excluye": ["Compras en la app"],
    "recorrido_principal": ["Abre la app", "Busca", "Elige una sucursal"],
    "requisitos_funcionales": [
        {"id": "RF-01", "descripcion": "Buscar medicamentos", "criterios_aceptacion": ["Sugerencias desde 3 caracteres"]},
        {"id": "RF-02", "descripcion": "Listar sucursales", "criterios_aceptacion": ["Solo con stock"]},
    ],
    "reglas_negocio": [{"id": "RN-01", "descripcion": "Solo sucursales con stock"}],
    "casos_borde": [{"situacion": "Sin conexión", "comportamiento": "Mensaje y reintentar"}],
    "seguridad": ["No se guardan datos personales"],
    "restricciones": ["Solo RM"],
    "riesgos": ["Los sitios pueden cambiar"],
}

DATOS = {
    "motor": "PostgreSQL 16",
    "explicacion": "Cadenas, sucursales y productos con stock por sucursal.",
    "entidades": [
        {
            "nombre": "cadena",
            "atributos": [
                {"nombre": "id", "tipo": "SMALLINT", "pk": True, "nulo": False},
                {"nombre": "nombre", "tipo": "VARCHAR(60)", "nulo": False, "unico": True},
            ],
        },
        {
            "nombre": "sucursal",
            "atributos": [
                {"nombre": "id", "tipo": "BIGINT", "pk": True, "nulo": False},
                {"nombre": "cadena_id", "tipo": "SMALLINT", "fk": "cadena.id", "nulo": False},
                {"nombre": "latitud", "tipo": "DECIMAL(9,6)", "nulo": False},
            ],
            "indices": [{"columnas": ["latitud"]}],
        },
        {
            "nombre": "stock_sucursal",
            "atributos": [
                {"nombre": "sucursal_id", "tipo": "BIGINT", "pk": True, "fk": "sucursal.id"},
                {"nombre": "sku", "tipo": "VARCHAR(60)", "pk": True},
                {"nombre": "cantidad", "tipo": "INTEGER"},
            ],
            "restricciones": ["CHECK (cantidad >= 0)"],
        },
    ],
    "relaciones": [
        {"origen": "cadena", "destino": "sucursal", "cardinalidad": "1:N", "descripcion": "tiene"},
        {"origen": "sucursal", "destino": "stock_sucursal", "cardinalidad": "1:N", "descripcion": "informa"},
    ],
}

API = {
    "convenciones": {
        "ruta_base": "/api/v1",
        "autenticacion": "Ninguna: API pública de solo lectura.",
        "formato_error": '{"error": {"codigo": "...", "mensaje": "..."}}',
    },
    "endpoints": [
        {
            "id": "EP-01",
            "metodo": "GET",
            "ruta": "/api/v1/productos/sugerencias",
            "descripcion": "Sugerencias",
            "requisitos": ["RF-01"],
            "entidades": ["cadena"],
            "parametros": [{"nombre": "q", "ubicacion": "query", "tipo": "string"}],
            "respuestas": [{"codigo": 200, "cuando": "Siempre"}, {"codigo": 422, "cuando": "q corto"}],
        },
        {
            "id": "EP-02",
            "metodo": "GET",
            "ruta": "/api/v1/sucursales/{sucursal_id}",
            "descripcion": "Detalle",
            "requisitos": ["RF-02"],
            "entidades": ["sucursal", "stock_sucursal"],
            "parametros": [{"nombre": "sucursal_id", "ubicacion": "ruta", "tipo": "integer"}],
            "respuestas": [{"codigo": 200, "cuando": "Existe"}, {"codigo": 404, "cuando": "No existe"}],
        },
    ],
}

FRONTEND = {
    "plataforma": "Android (React Native)",
    "pantallas": [
        {
            "id": "PANT-01",
            "nombre": "Búsqueda",
            "componentes": ["Campo de búsqueda", "Lista de sugerencias"],
            "acciones": [{"etiqueta": "Buscar", "endpoint": "EP-01", "navega_a": "PANT-02"}],
            "estados_especiales": ["Sin resultados"],
        },
        {
            "id": "PANT-02",
            "nombre": "Detalle",
            "componentes": ["Datos de la sucursal", "Stock y precio"],
            "acciones": [{"etiqueta": "Ver", "endpoint": "EP-02"}],
            "estados_especiales": ["404"],
        },
    ],
    "navegacion": [
        {"desde": "PANT-01", "hacia": "PANT-02", "disparador": "elige sugerencia"},
        {"desde": "PANT-02", "hacia": "Google Maps", "disparador": "Cómo llegar"},
    ],
    "formatos": ["Precio: $1.990"],
    "casos_uso": [
        {
            "id": "CU-01", "nombre": "Buscar y comparar un medicamento", "actor": "U-01",
            "precondicion": "Ninguna", "pasos": ["Escribe el nombre en PANT-01", "Ve las sucursales con stock"],
            "resultado": "Ve las sucursales con stock y su precio", "requisitos": ["RF-01", "RF-02"], "pantallas": ["PANT-01"],
        }
    ],
}

# T94: pruebas con origen verificado (citan textos del PRODUCTO y la API de arriba).
PRUEBAS = {
    "enfoque": "Unitarias para las reglas de búsqueda y stock; funcionales para buscar y ver una sucursal.",
    "hora_base": "2026-11-16T10:00:00-03:00",  # T182: una sola hora simulada para todas las pruebas
    "casos": [
        {
            "id": "PR-01", "nombre": "Sugiere desde 3 caracteres", "tipo": "unitaria", "clase": "borde",
            "origen": "RF-01", "cita": "Sugerencias desde 3 caracteres", "componente": "EP-01",
            "calculo": "'par' tiene 3 caracteres; 3 ≥ 3 → se acepta",
            "dado": "Existe 'Paracetamol 500 mg'", "cuando": "Se escribe 'par'", "entonces": "Responde 200 y aparece 'Paracetamol 500 mg'",
        },
        {
            "id": "PR-02", "nombre": "No sugiere con 2 caracteres", "tipo": "unitaria", "clase": "borde",
            "origen": "RF-01", "cita": "Sugerencias desde 3 caracteres", "componente": "EP-01",
            "calculo": "'pa' tiene 2 caracteres; 2 < 3 → no sugiere",
            "dado": "Existe 'Paracetamol 500 mg'", "cuando": "Se escribe 'pa'", "entonces": "Responde 422 sin sugerencias",
        },
        {
            "id": "PR-03", "nombre": "Lista solo sucursales con stock", "tipo": "funcional", "clase": "normal",
            "origen": "RF-02", "cita": "Solo con stock", "componente": "EP-02",
            "dado": "Sucursal A con 4 unidades y B con 0", "cuando": "Se listan las sucursales", "entonces": "Solo aparece A",
        },
        {
            "id": "PR-04", "nombre": "Sucursal inexistente", "tipo": "funcional", "clase": "error",
            "origen": "EP-02", "cita": "404 No existe", "componente": "EP-02",
            "dado": "No existe la sucursal 999", "cuando": "Se pide su detalle", "entonces": "Responde 404",
        },
        {
            "id": "PR-05", "nombre": "Stock cero no se muestra", "tipo": "unitaria", "clase": "borde",
            "origen": "RN-01", "cita": "Solo sucursales con stock", "componente": "Regla de stock",
            "dado": "Sucursal con cantidad 0", "cuando": "Se arma la lista", "entonces": "No aparece",
        },
        {
            "id": "PR-06", "nombre": "Sin conexión", "tipo": "funcional", "clase": "error",
            "origen": "CB-01", "cita": "Sin conexión: Mensaje y reintentar", "componente": "PANT-01",
            "dado": "El teléfono no tiene internet", "cuando": "Se busca", "entonces": "Se ve un mensaje y el botón Reintentar",
        },
        {
            "id": "PR-07", "nombre": "Sucursal sin stock no aparece", "tipo": "funcional", "clase": "borde",
            "origen": "RF-02", "cita": "Solo con stock", "componente": "EP-02",
            "dado": "Todas las sucursales con 0 unidades", "cuando": "Se listan", "entonces": "Lista vacía con mensaje",
        },
    ],
    "datos_prueba": [
        {
            "nombre": "cadenas", "entidad": "cadena", "proposito": "Pruebas y demo",
            "registros": '[{"id": 1, "nombre": "Cadena Norte"}, {"id": 2, "nombre": "Cadena Sur"}]',
        }
    ],
}

ARQUITECTURA = {
    "arquitectura_base": "movil-api-procesos",
    "justificacion": "La extracción requiere procesos largos (RF-02).",
    "componentes": [{"nombre": "api", "tecnologia": "FastAPI", "responsabilidad": "API REST"}],
    "base_datos": "PostgreSQL 16",
    "backend": "Python 3.12 + FastAPI",
    "frontend": "React Native + Expo",
    "comunicacion": "HTTPS JSON",
    "autenticacion": "No aplica: no hay cuentas.",
    "autorizacion": "No aplica: todo es público y de solo lectura.",
    "despliegue": [
        {"nombre": "api", "imagen": "build backend/Dockerfile.api", "puertos": ["8000 (interno)"], "redes": ["privada"], "depende_de": ["db"]},
        {"nombre": "db", "imagen": "postgres:16", "redes": ["privada"], "volumenes": ["db-data:/var/lib/postgresql/data"]},
    ],
    "variables_entorno": [
        {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql://...", "descripcion": "Conexión"},
        {"nombre": "POSTGRES_PASSWORD", "servicio": "db", "ejemplo": "cambia_esto", "descripcion": "Clave de la base"},
    ],
    "ambientes": [{"nombre": "Desarrollo", "descripcion": "docker compose local"}],
    "observabilidad": ["Logs JSON", "Health check"],
    "compatibilidad": ["Chrome, Edge y Firefox: las 2 últimas versiones", "Safari 16.4 o superior"],
    "eliminacion_datos": ["La cuenta se elimina a pedido del usuario en 30 días, respaldos incluidos"],
    # T78: datos que arquitectura.md necesita además de lo anterior
    "stack": [
        {"capa": "Backend", "tecnologia": "Python + FastAPI", "version": "3.12", "librerias": ["SQLAlchemy 2 (ORM)"]},
        {"capa": "Base de datos", "tecnologia": "PostgreSQL", "version": "16"},
        {"capa": "App móvil", "tecnologia": "React Native + Expo", "version": "Expo SDK 50 (React Native 0.73)"},
        {"capa": "Pruebas", "tecnologia": "pytest", "version": "8"},
    ],
    "estructura_repositorio": [
        {"ruta": "backend/", "proposito": "API"},
        {"ruta": "backend/Dockerfile.api", "proposito": "Imagen de la API"},
        {"ruta": "mobile/", "proposito": "App"},
    ],
    "seguridad": ["HTTPS con Caddy", "Secretos solo en .env"],
    "detalle_componentes": [{"nombre": "API", "decisiones": ["Las rutas validan y llaman a los servicios"]}],
    "pruebas": ["pytest para la API"],
}

ARTEFACTOS = {
    Etapa.PRODUCTO: PRODUCTO,
    Etapa.DATOS: DATOS,
    Etapa.API: API,
    Etapa.FRONTEND: FRONTEND,
    Etapa.PRUEBAS: PRUEBAS,
    Etapa.ARQUITECTURA: ARQUITECTURA,
}


@pytest.fixture
def proyecto() -> Proyecto:
    return Proyecto.nuevo("Farmacias", "Comparar ofertas de farmacias cercanas")


@pytest.fixture
def falso() -> ProveedorFalso:
    return ProveedorFalso()


@pytest.fixture
def orquestador(proyecto, falso) -> Orquestador:
    return Orquestador(proyecto, falso, max_reintentos=2)


def completar_hasta(proyecto: Proyecto, ultima: Etapa) -> Proyecto:
    """Llena y aprueba directamente las etapas hasta `ultima` (incluida)."""
    from ideator.esquemas.artefactos import ARTEFACTOS as MODELOS
    from ideator.esquemas.comunes import ORDEN_ETAPAS

    for etapa in ORDEN_ETAPAS[: ORDEN_ETAPAS.index(ultima) + 1]:
        artefacto = MODELOS[etapa].model_validate(ARTEFACTOS[etapa]).model_dump(mode="json")
        proyecto.guardar_artefacto(etapa, artefacto, "fixture")
        proyecto.etapas[etapa].estado = EstadoEtapa.APROBADA
    siguiente = ORDEN_ETAPAS[ORDEN_ETAPAS.index(ultima) + 1]
    proyecto.etapas[siguiente].estado = EstadoEtapa.EN_CURSO
    proyecto.etapa_actual = siguiente
    return proyecto


@pytest.fixture
def proyecto_completo(proyecto) -> Proyecto:
    return completar_hasta(proyecto, Etapa.ARQUITECTURA)
