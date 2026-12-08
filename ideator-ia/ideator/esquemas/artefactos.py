"""Artefactos estructurados que produce cada etapa.

Cada artefacto parte vacío y la IA lo va llenando turno a turno. Las descripciones
de los campos se envían a la IA como guía, así que están escritas para ella.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ideator.esquemas.comunes import Base, Etapa

# ---------------------------------------------------------------------------
# Etapa 1: Producto
# ---------------------------------------------------------------------------


class TipoUsuario(Base):
    id: str = Field(description="Identificador estable, ej. 'U-01'.")
    nombre: str
    descripcion: str = ""
    objetivos: list[str] = Field(default_factory=list)


class ResultadoEsperado(Base):
    criterio: str = Field(description="Qué se mide, ej. 'Rapidez'.")
    meta: str = Field(description="Meta verificable, ej. 'Encuentra la sucursal en menos de 2 minutos'.")


class RequisitoFuncional(Base):
    id: str = Field(description="Identificador estable, ej. 'RF-01'.")
    descripcion: str
    usuario: str | None = Field(default=None, description="Tipo de usuario o actor que lo usa.")
    prioridad: Literal["alta", "media", "baja"] = "media"
    criterios_aceptacion: list[str] = Field(
        default_factory=list, description="Condiciones verificables para darlo por cumplido."
    )


class ReglaNegocio(Base):
    id: str = Field(description="Identificador estable, ej. 'RN-01'.")
    descripcion: str


class Integracion(Base):
    nombre: str
    proposito: str = ""
    tipo: str | None = Field(default=None, description="Ej. 'sitio web', 'API REST', 'archivo público'.")
    acceso: str | None = Field(
        default=None,
        description=(
            "Cómo se obtienen sus datos, con palabras del equipo (T117): si tiene una API oficial, un archivo "
            "público o hay que leer su sitio web, si hay permiso o acuerdo y qué datos entrega. Sin esto, la IA "
            "implementadora no puede construir la conexión."
        ),
    )


class CasoBorde(Base):
    situacion: str
    comportamiento: str
    donde: str | None = Field(default=None, description="Paso del recorrido o pantalla donde ocurre, ej. 'Al buscar'.")


class Definicion(Base):
    termino: str = Field(description="Término del dominio con un significado preciso, ej. 'Producto equivalente'.")
    definicion: str = Field(description="Definición verificable: condiciones exactas, unidades, umbrales.")


class ArtefactoProducto(Base):
    nombre_producto: str | None = Field(default=None, description="Nombre del producto (puede ser provisional).")
    resumen: str | None = Field(default=None, description="Qué es el producto en 2 a 4 frases.")
    problema: str | None = Field(default=None, description="Problema que resuelve y para quién.")
    contexto: str | None = Field(default=None, description="Dónde y cuándo ocurre el problema; alcance geográfico.")
    usuarios: list[TipoUsuario] = Field(default_factory=list, description="Tipos de usuario y actores del sistema.")
    resultados_esperados: list[ResultadoEsperado] = Field(
        default_factory=list, description="Cómo se sabrá que el producto cumple su propósito."
    )
    plataformas: list[str] = Field(default_factory=list, description="Ej. 'web', 'Android', 'iOS'.")
    mvp_incluye: list[str] = Field(default_factory=list, description="Funcionalidades dentro del MVP.")
    mvp_excluye: list[str] = Field(default_factory=list, description="Lo que queda explícitamente fuera del MVP.")
    recorrido_principal: list[str] = Field(
        default_factory=list, description="Pasos del recorrido que entrega el valor principal, en orden."
    )
    requisitos_funcionales: list[RequisitoFuncional] = Field(default_factory=list)
    definiciones: list[Definicion] = Field(
        default_factory=list,
        description="Términos del dominio que las reglas y requisitos usan, con su significado exacto.",
    )
    reglas_negocio: list[ReglaNegocio] = Field(default_factory=list)
    restricciones: list[str] = Field(default_factory=list, description="Restricciones técnicas o de negocio.")
    integraciones: list[Integracion] = Field(default_factory=list, description="Sistemas o fuentes externas.")
    seguridad: list[str] = Field(default_factory=list, description="Condiciones de seguridad y privacidad.")
    casos_borde: list[CasoBorde] = Field(
        default_factory=list,
        description=(
            "Qué pasa cuando falta información, una acción falla, no hay permisos, un recurso no existe, "
            "los datos son inválidos o una dependencia externa no está disponible."
        ),
    )
    riesgos: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Etapa 2: Modelo de datos
# ---------------------------------------------------------------------------


class Atributo(Base):
    nombre: str
    tipo: str = Field(description="Tipo SQL concreto del motor elegido, ej. 'VARCHAR(60)', 'BIGINT', 'TIMESTAMPTZ'.")
    pk: bool = False
    fk: str | None = Field(default=None, description="Referencia con formato 'entidad.atributo'.")
    nulo: bool = Field(default=True, description="true si acepta NULL.")
    unico: bool = False
    default: str | None = Field(
        default=None,
        description=(
            "Valor por defecto SQL (ej. 'TRUE', 'now()', '0'). Para una clave primaria entera que genera la base "
            "(un id que nadie escribe a mano) escribe 'IDENTITY': así el DDL la declara autogenerada y la IA "
            "implementadora no tiene que adivinar cómo se crean los ids."
        ),
    )
    descripcion: str | None = None


class Indice(Base):
    columnas: list[str]
    unico: bool = False
    metodo: str | None = Field(
        default=None,
        description=(
            "Método del índice si no es el normal (btree): 'gin', 'gist', 'hash' o 'brin'. Una búsqueda por "
            "trigramas, texto completo o JSON necesita 'gin' o 'gist'; con btree no sirve."
        ),
    )
    operadores: str | None = Field(
        default=None, description="Clase de operadores del índice, ej. 'gin_trgm_ops' para trigramas con pg_trgm."
    )
    condicion: str | None = Field(
        default=None,
        description=(
            "Solo para un índice parcial (que vale para algunas filas): la condición SQL, sin WHERE, ej. "
            "\"estado IN ('activo', 'pendiente')\". Sin condición, el índice aplica a todas las filas (T142)."
        ),
    )
    descripcion: str | None = None


class Entidad(Base):
    nombre: str = Field(description="Nombre de la tabla en snake_case.")
    descripcion: str = ""
    atributos: list[Atributo] = Field(default_factory=list)
    indices: list[Indice] = Field(default_factory=list)
    restricciones: list[str] = Field(default_factory=list, description="Ej. 'CHECK (precio > 0)', 'UNIQUE (a, b)'.")

    @model_validator(mode="after")
    def _largo_alcanza_para_los_valores(self):
        """T172 (ensayo 3, error del DDL): horario_toma.tipo era VARCHAR(10) con valores 'fijo_diario' o 'intervalo';
        'fijo_diario' tiene 11 caracteres y el INSERT fallaba («value too long for type character varying(10)»).
        Si una columna de texto con largo fijo enumera sus valores (en su descripción «Valores: 'a' o 'b'» o en un
        CHECK «col IN ('a', 'b')»), el largo se amplía hasta el valor más largo."""
        for a in self.atributos:
            m = _TEXTO_CON_LARGO.fullmatch((a.tipo or "").strip())
            if not m:
                continue
            valores = []
            if a.descripcion and re.search(r"valores?", a.descripcion, re.I):
                valores += re.findall(r"'([^']*)'", a.descripcion)
            for r in self.restricciones:
                for lista in re.findall(rf"\b{re.escape(a.nombre)}\s+IN\s*\(([^)]*)\)", r, re.I):
                    valores += re.findall(r"'([^']*)'", lista)
            largo = max((len(v) for v in valores), default=0)
            if largo > int(m.group(2)):
                a.tipo = f"{m.group(1)}({largo})"
        return self


_TEXTO_CON_LARGO = re.compile(r"((?:VARCHAR|CHARACTER VARYING|CHAR|CHARACTER))\s*\(\s*(\d+)\s*\)", re.I)


class Relacion(Base):
    origen: str = Field(description="Entidad del lado 1 (o la primera en N:M).")
    destino: str
    cardinalidad: Literal["1:1", "1:N", "N:M"]
    descripcion: str | None = None
    tabla_intermedia: str | None = Field(default=None, description="Solo para N:M.")

    @model_validator(mode="before")
    @classmethod
    def _cardinalidad_al_derecho(cls, datos):
        """T137 (error 15): «N:1» es la misma relación que «1:N» mirada al revés. Antes se rechazaba con un 422
        («Input should be '1:1', '1:N' or 'N:M'») que el cliente no entendía; ahora se dan vuelta origen y destino.
        También «1:n», «1-N», «uno a muchos», «M:N» o «N:N»."""
        if not isinstance(datos, dict) or not isinstance(datos.get("cardinalidad"), str):
            return datos
        crudo = datos["cardinalidad"].strip().upper().replace(" ", "")
        crudo = re.sub(r"[-–/A]", ":", crudo) if re.fullmatch(r"[1NM][-–/A][1NM]", crudo) else crudo
        palabras = {"UNOAUNO": "1:1", "UNOAMUCHOS": "1:N", "MUCHOSAUNO": "N:1", "MUCHOSAMUCHOS": "N:M"}
        crudo = palabras.get(crudo, crudo).replace("M:1", "N:1").replace("1:M", "1:N")
        if crudo in ("N:N", "M:N", "M:M"):
            crudo = "N:M"
        datos = dict(datos)
        if crudo == "N:1":
            datos["origen"], datos["destino"], crudo = datos.get("destino"), datos.get("origen"), "1:N"
        datos["cardinalidad"] = crudo if crudo in ("1:1", "1:N", "N:M") else datos["cardinalidad"]
        return datos


class ArtefactoDatos(Base):
    motor: str | None = Field(default=None, description="Motor de base de datos, ej. 'PostgreSQL 16'.")
    extensiones: list[str] = Field(
        default_factory=list,
        description="Extensiones del motor que el modelo necesita (ej. 'pg_trgm', 'unaccent'); el DDL las crea primero.",
    )
    explicacion: str | None = Field(default=None, description="Explicación general del modelo.")
    entidades: list[Entidad] = Field(default_factory=list)
    relaciones: list[Relacion] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Etapa 3: Backend y API
# ---------------------------------------------------------------------------


class Parametro(Base):
    nombre: str
    ubicacion: Literal["ruta", "query", "header", "cuerpo"]
    tipo: str
    obligatorio: bool = True
    validacion: str | None = None


class RespuestaEndpoint(Base):
    codigo: int = Field(description="Código HTTP, ej. 200, 201, 204, 400, 401, 403, 404, 409, 422, 500.")
    cuando: str
    codigo_error: str | None = Field(default=None, description="Código de error de la aplicación, si aplica.")
    ejemplo: str | None = Field(
        default=None,
        description=(
            "Ejemplo del cuerpo de la respuesta: un JSON COMPLETO escrito como texto, con todas sus llaves y "
            "comillas cerradas, ej. '{\"error\": \"INVALID_PARAM\", \"mensaje\": \"Falta el nombre\"}'. "
            "Si no cierra, el sistema lo rechaza (T117)."
        ),
    )


class Endpoint(Base):
    id: str = Field(description="Identificador estable, ej. 'EP-01'.")
    metodo: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    ruta: str
    descripcion: str
    requisitos: list[str] = Field(
        default_factory=list,
        description="IDs de Producto que cubre (RF-01, RN-01, CB-01 o DEF-01). Nunca códigos de pregunta (P-015).",
    )
    entidades: list[str] = Field(default_factory=list, description="Entidades del modelo que usa.")

    @field_validator("requisitos", mode="before")
    @classmethod
    def _sin_codigos_de_pregunta(cls, valor):
        """T156 (Salud Familiar, 4-dic): la IA puso P-005, P-015… (las preguntas que motivaron el endpoint) como
        «requisitos». Cada uno sumaba el error «referencia el requisito 'P-015', que no existe en Producto» que el
        usuario no podía arreglar (pendientes 46 → 55). Una pregunta no es un requisito: se quita de la lista."""
        if isinstance(valor, list):
            return [v for v in valor if not (isinstance(v, str) and re.fullmatch(r"\s*P-\d+\s*", v, re.IGNORECASE))]
        return valor

    requiere_autenticacion: bool = False
    roles: list[str] = Field(default_factory=list, description="Roles autorizados; vacío si no aplica.")
    parametros: list[Parametro] = Field(default_factory=list)
    cuerpo_ejemplo: str | None = Field(
        default=None, description="Ejemplo del cuerpo de la solicitud: un JSON COMPLETO y cerrado, escrito como texto."
    )
    respuestas: list[RespuestaEndpoint] = Field(default_factory=list)


class ConvencionesApi(Base):
    ruta_base: str | None = None
    formato: str | None = Field(default=None, description="Formato de datos, fechas, montos.")
    autenticacion: str | None = Field(default=None, description="Cómo se autentica, o por qué no aplica.")
    formato_error: str | None = Field(default=None, description="Estructura JSON común de los errores.")
    otras: list[str] = Field(default_factory=list, description="Paginación, límites de uso, versionado, etc.")


class ArtefactoApi(Base):
    convenciones: ConvencionesApi = Field(default_factory=ConvencionesApi)
    endpoints: list[Endpoint] = Field(default_factory=list)

    @model_validator(mode="after")
    def _rutas_relativas_a_la_base(self):
        """T165 (ensayo 2 Salud Familiar, 4-dic): la propuesta por partes dejó EP-01 a EP-31 como «/perfiles/…» y
        EP-32 a EP-46 como «/api/v1/perfiles/…», aunque la convención dice que las rutas van relativas a la ruta
        base. Quien implementa no sabe si existe «/api/v1/api/v1/…». Se quita la base repetida al inicio."""
        base = (self.convenciones.ruta_base or "").strip().rstrip("/")
        con_base = [e for e in self.endpoints if base and (e.ruta or "").strip().startswith(base + "/")]
        # Solo si están mezcladas: si TODAS traen la base, el documento es coherente y se deja como está.
        if base and base != "/" and 0 < len(con_base) < len(self.endpoints):
            for endpoint in con_base:
                endpoint.ruta = endpoint.ruta.strip()[len(base):]
        return self


# ---------------------------------------------------------------------------
# Etapa 4: Frontend
# ---------------------------------------------------------------------------


class AccionPantalla(Base):
    etiqueta: str
    endpoint: str | None = Field(default=None, description="ID del endpoint que llama, ej. 'EP-03'.")
    navega_a: str | None = Field(default=None, description="ID de la pantalla destino, ej. 'PANT-04'.")


class Pantalla(Base):
    id: str = Field(description="Identificador estable, ej. 'PANT-01'.")
    nombre: str
    proposito: str = ""
    roles: list[str] = Field(default_factory=list, description="Quién la ve; vacío si todos.")
    componentes: list[str] = Field(default_factory=list)
    acciones: list[AccionPantalla] = Field(default_factory=list)
    estados_especiales: list[str] = Field(default_factory=list, description="Vacío, error, carga, sin permisos.")
    wireframe: str | None = Field(default=None, description="Boceto ASCII opcional.")


class Navegacion(Base):
    desde: str
    hacia: str
    disparador: str


class CasoUso(Base):
    """T184: un caso de uso (CU) completo, de punta a punta, como lo vive un actor en las pantallas."""

    id: str = Field(description="Identificador estable, ej. 'CU-01'.")
    nombre: str = Field(description="Qué logra el actor, ej. 'Reservar una hora'.")
    actor: str = Field(default="", description="Tipo de usuario (U-xx o su nombre) que lo inicia.")
    precondicion: str = Field(default="", description="Qué debe ser cierto antes de empezar (sesión, datos que ya existen).")
    pasos: list[str] = Field(default_factory=list, description="Pasos en orden, nombrando la pantalla (PANT-xx) de cada uno.")
    resultado: str = Field(default="", description="Qué queda hecho o guardado al terminar.")
    requisitos: list[str] = Field(default_factory=list, description="RF que cubre, ej. ['RF-01', 'RF-03'].")
    pantallas: list[str] = Field(default_factory=list, description="PANT que recorre, en orden.")


class ArtefactoFrontend(Base):
    plataforma: str | None = None
    pantallas: list[Pantalla] = Field(default_factory=list)
    navegacion: list[Navegacion] = Field(default_factory=list)
    formatos: list[str] = Field(default_factory=list, description="Formatos de texto: montos, fechas, distancias.")
    casos_uso: list[CasoUso] = Field(
        default_factory=list,
        description=(
            "T184: casos de uso CU-01, CU-02…: uno por cada objetivo de un actor (todo RF queda en al menos uno), con "
            "actor, precondición, pasos por pantalla y resultado."
        ),
    )


# ---------------------------------------------------------------------------
# Etapa 5: Pruebas (T94)
# ---------------------------------------------------------------------------


class CasoPrueba(Base):
    id: str = Field(description="Identificador estable, ej. 'PR-01'.")
    nombre: str = Field(description="Qué verifica, en una frase, ej. 'No lista sucursales sin stock'.")
    tipo: Literal["unitaria", "integracion", "funcional"] = Field(
        default="unitaria",
        description=(
            "'unitaria': una regla o cálculo aislado. 'integracion' (T182): dos partes reales que cooperan (API + base "
            "de datos, permisos + archivos, tarea programada + datos guardados, reintento + restricción única). "
            "'funcional': un caso de uso completo desde la pantalla o la API."
        ),
    )

    @field_validator("tipo", mode="before")
    @classmethod
    def _tipo_sin_tilde(cls, valor):
        # «integración», «Integracion», «e2e»… → los tres tipos que conoce ThinkIT.
        texto = str(valor or "").strip().lower()
        if texto.startswith("integra"):
            return "integracion"
        if texto in ("e2e", "end-to-end", "extremo a extremo", "aceptacion", "aceptación"):
            return "funcional"
        return texto or "unitaria"
    clase: Literal["normal", "borde", "error", "permiso"] = Field(
        default="normal",
        description=(
            "'normal': el caso habitual. 'borde': el límite de una regla (justo en el umbral, vacío, máximo). "
            "'error': datos inválidos o una dependencia que falla. 'permiso': alguien sin el rol necesario."
        ),
    )
    origen: str = Field(
        description=(
            "ID de lo que justifica la prueba: 'RF-02' (requisito), 'RN-01' (regla), 'CB-03' (caso borde), "
            "'DEF-01' (definición), 'EP-04' (endpoint), 'PANT-02' (pantalla), 'P-012' (respuesta del usuario) o "
            "'usuario' (lo pidió el equipo en este chat)."
        )
    )
    cita: str = Field(
        description=(
            "Copia textual del criterio, regla, caso borde o respuesta de 'origen' que esta prueba verifica. "
            "El sistema la compara con la especificación aprobada y descarta la prueba si no está ahí."
        )
    )
    componente: str | None = Field(
        default=None, description="Qué se prueba: un endpoint ('EP-03'), una pantalla ('PANT-02') o la regla/cálculo."
    )
    calculo: str | None = Field(
        default=None,
        description=(
            "Obligatorio cuando la regla citada tiene un número (horas, minutos, km, cantidades, porcentajes): la "
            "cuenta del borde con los datos de 'dado', ej. '20:00 − 14:00 = 6 h; 6 h < 12 h → visible'. El sistema "
            "comprueba que la cuenta use el número de la regla y que sea verdadera (T117), que use los mismos datos "
            "(fechas, horas, cantidades) que 'dado' y que lo que concluye coincida con 'entonces' (T137)."
        ),
    )
    dado: str = Field(description="Situación inicial y datos de entrada concretos.")
    cuando: str = Field(description="La acción que se ejecuta.")
    entonces: str = Field(description="El resultado esperado, verificable (valor, código HTTP, mensaje, estado).")


class ConjuntoDatos(Base):
    nombre: str = Field(description="Nombre corto, ej. 'sucursales_de_ejemplo'.")
    entidad: str = Field(description="Entidad del modelo de datos a la que pertenecen los registros.")
    proposito: str = Field(default="", description="Para qué sirven: pruebas, una demo, un gráfico, la carga inicial.")
    registros: str = Field(
        description="Arreglo JSON de objetos cuyas claves son atributos de la entidad, ej. '[{\"id\": 1, \"nombre\": \"Centro\"}]'."
    )


class ArtefactoPruebas(Base):
    enfoque: str | None = Field(
        default=None,
        description="En 2 a 4 frases: qué se cubre con pruebas unitarias, qué con integración y qué con funcionales.",
    )
    # T182: en Salud Familiar quedaron dos horas base (2026-05-20 en un supuesto viejo y 2026-12-03 en los datos). Una
    # sola, declarada aquí, y cada prueba que necesita otra la fija en su «dado».
    hora_base: str | None = Field(
        default=None,
        description=(
            "La hora simulada común de TODAS las pruebas, en ISO 8601 con zona (ej. '2026-12-03T09:00:00-03:00'). "
            "Las fechas de 'datos_prueba' se escriben pensando en ella. Una prueba que necesita otra hora la fija en su 'dado'."
        ),
    )
    casos: list[CasoPrueba] = Field(
        default_factory=list,
        description="Pruebas derivadas de la especificación aprobada, cada una con su origen y la cita que verifica.",
    )
    datos_prueba: list[ConjuntoDatos] = Field(
        default_factory=list,
        description="Datos de ejemplo para las pruebas, la demo y los gráficos: registros concretos de las entidades.",
    )


class BasePruebas(Base):
    """T139: la primera llamada de la propuesta por partes: el enfoque y los datos, sin las pruebas."""

    enfoque: str | None = ArtefactoPruebas.model_fields["enfoque"]
    hora_base: str | None = ArtefactoPruebas.model_fields["hora_base"]
    datos_prueba: list[ConjuntoDatos] = ArtefactoPruebas.model_fields["datos_prueba"]


# ---------------------------------------------------------------------------
# Etapa 6: Arquitectura
# ---------------------------------------------------------------------------


class Componente(Base):
    nombre: str
    tecnologia: str
    responsabilidad: str = ""


class RutaRepositorio(Base):
    ruta: str = Field(description="Ruta relativa, ej. 'app/' (carpeta, termina en /) o 'app/main.py' (archivo).")
    proposito: str = Field(default="", description="Qué va ahí, en una frase corta.")


class ServicioDespliegue(Base):
    nombre: str
    imagen: str = Field(description="Imagen de Docker o 'build <ruta del Dockerfile>'.")
    puertos: list[str] = Field(default_factory=list, description="Ej. '443:443' o '8000 (interno)'.")
    redes: list[str] = Field(default_factory=list)
    volumenes: list[str] = Field(default_factory=list)
    depende_de: list[str] = Field(default_factory=list)
    comando: str | None = Field(
        default=None, description="Comando con que arranca el contenedor, ej. 'uvicorn app.main:app --host 0.0.0.0 --port 8000'."
    )
    health_check: str | None = Field(
        default=None, description="Comando que verifica que el servicio está sano, ej. 'curl -f http://localhost:8000/health'."
    )


class TecnologiaStack(Base):
    capa: str = Field(description="Ej. 'Backend', 'Frontend', 'Base de datos', 'Pruebas', 'Infraestructura'.")
    tecnologia: str = Field(description="Ej. 'Python + FastAPI'.")
    version: str | None = Field(default=None, description="Versión concreta o 'estable más reciente', ej. '3.12'.")
    librerias: list[str] = Field(default_factory=list, description="Librerías principales de esa capa y para qué, ej. 'SQLAlchemy 2 (ORM)'.")


class DetalleComponente(Base):
    nombre: str = Field(description="Componente del diseño, ej. 'API', 'App web', 'Procesos programados'.")
    decisiones: list[str] = Field(
        default_factory=list,
        description=(
            "Decisiones internas concretas: capas y responsabilidades, manejo de errores y códigos, validaciones, "
            "CORS, límites de uso, zona horaria, caché, tareas programadas y su horario, etc."
        ),
    )


class VariableEntorno(Base):
    nombre: str
    servicio: str = ""
    ejemplo: str = ""
    descripcion: str = ""


class Ambiente(Base):
    nombre: str
    descripcion: str


class ArtefactoArquitectura(Base):
    arquitectura_base: str | None = Field(default=None, description="ID de la arquitectura del catálogo.")
    justificacion: str | None = None
    alternativas_descartadas: list[str] = Field(default_factory=list)
    componentes: list[Componente] = Field(default_factory=list)
    stack: list[TecnologiaStack] = Field(
        default_factory=list, description="Tecnologías por capa, con versión y librerías principales."
    )
    base_datos: str | None = None
    backend: str | None = None
    frontend: str | None = None
    comunicacion: str | None = Field(default=None, description="Cómo se comunican los componentes.")
    autenticacion: str | None = Field(default=None, description="Cómo se valida la identidad y la sesión, o por qué no aplica.")
    autorizacion: str | None = Field(default=None, description="Cómo el backend decide los permisos.")
    seguridad: list[str] = Field(
        default_factory=list,
        description="Medidas de seguridad además de la autenticación: HTTPS, secretos, CORS, límites de uso, validación, datos sensibles.",
    )
    detalle_componentes: list[DetalleComponente] = Field(
        default_factory=list, description="Diseño interno de cada componente que la IA implementadora debe respetar."
    )
    despliegue: list[ServicioDespliegue] = Field(default_factory=list)
    variables_entorno: list[VariableEntorno] = Field(default_factory=list)
    ambientes: list[Ambiente] = Field(default_factory=list)
    observabilidad: list[str] = Field(default_factory=list, description="Logs, métricas, trazas, health checks.")
    compatibilidad: list[str] = Field(
        default_factory=list,
        description=(
            "T184: dispositivos, sistemas y navegadores compatibles con versión mínima (ej. 'iOS 16 o superior', "
            "'Android 10 (API 29) o superior', 'Chrome, Edge y Firefox: las 2 últimas versiones', 'Safari 16.4+') y "
            "sus limitaciones reales (notificaciones, sin conexión)."
        ),
    )
    eliminacion_datos: list[str] = Field(
        default_factory=list,
        description=(
            "T184: cómo se eliminan los datos: quién lo pide y quién lo ejecuta, qué pasa con los originales (archivos), "
            "con los datos derivados, con la auditoría y con los respaldos, y en qué plazo."
        ),
    )
    estructura_repositorio: list[RutaRepositorio] = Field(
        default_factory=list,
        description=(
            "Árbol del repositorio como lista de rutas con su propósito (T117): una por carpeta o archivo "
            "importante, ej. {ruta: 'app/', proposito: 'API'}. El documento dibuja el árbol con ellas."
        ),
    )
    pruebas: list[str] = Field(
        default_factory=list,
        description=(
            "Cómo se automatizan las pruebas de la etapa Pruebas: herramienta por capa, carpeta, comando para correrlas "
            "y en qué momento corren (por ejemplo, en la integración continua)."
        ),
    )
    despliegue_produccion: list[str] = Field(
        default_factory=list,
        description="Pasos para publicar en producción: dónde corre, cómo se obtiene HTTPS, cómo se actualiza y respalda.",
    )
    riesgos_tecnicos: list[str] = Field(
        default_factory=list, description="Riesgos técnicos y qué hacer si ocurren."
    )

    @field_validator("estructura_repositorio", mode="before")
    @classmethod
    def _estructura_como_lista(cls, valor):
        """Antes de T117 era un texto libre. Un texto (o una lista de textos) pasa a lista de rutas con su
        propósito: cada línea «ruta — propósito» (o «ruta: propósito») es una ruta."""
        if valor is None:
            return []
        if isinstance(valor, str):
            valor = [linea for linea in valor.splitlines() if linea.strip()]
        if isinstance(valor, list):
            salida = []
            for item in valor:
                if isinstance(item, str):
                    limpia = re.sub(r"^[\s│├└─|`+\\-]+", "", item).strip()
                    partes = re.split(r"\s+(?:—|–|#)\s+|\s*:\s+|\s{2,}", limpia, maxsplit=1)
                    if partes and partes[0]:
                        salida.append({"ruta": partes[0].strip(), "proposito": partes[1].strip() if len(partes) > 1 else ""})
                else:
                    salida.append(item)
            return salida
        return valor


# ---------------------------------------------------------------------------
# Etapa 7: Revisión final
# ---------------------------------------------------------------------------


class DecisionFinal(Base):
    tema: str
    decision: str


class ArtefactoRevision(Base):
    decisiones_finales: list[DecisionFinal] = Field(
        default_factory=list,
        description="Decisiones tomadas en la revisión que no encajan en otra etapa.",
    )


ARTEFACTOS: dict[Etapa, type[Base]] = {
    Etapa.PRODUCTO: ArtefactoProducto,
    Etapa.DATOS: ArtefactoDatos,
    Etapa.API: ArtefactoApi,
    Etapa.FRONTEND: ArtefactoFrontend,
    Etapa.PRUEBAS: ArtefactoPruebas,
    Etapa.ARQUITECTURA: ArtefactoArquitectura,
    Etapa.REVISION: ArtefactoRevision,
}
