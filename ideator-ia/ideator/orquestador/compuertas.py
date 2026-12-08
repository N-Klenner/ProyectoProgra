"""Compuertas: qué debe cumplir una etapa para poder aprobarse.

Hay dos niveles:
- Lo que IMPIDE aprobar: el estado de la etapa, las etapas anteriores sin aprobar y las preguntas
  bloqueantes abiertas. Una bloqueante es una decisión vital del usuario y nunca queda pendiente.
- Los PENDIENTES: campos mínimos sin completar (checklist) y errores de consistencia. No impiden
  aprobar la etapa para que el equipo avance con fluidez, pero sí impiden generar los documentos
  (ver `preparacion.problemas_para_generar`), así que la especificación final igual sale completa.
"""

from __future__ import annotations

from ideator.esquemas.comunes import NOMBRES_ETAPA, ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador.consistencia import verificar_etapa
from ideator.orquestador.contradicciones import AVISO_ELECCION


# Datos que los documentos finales necesitan sí o sí. Antes de T56 solo se revisaban al llegar a la
# Revisión final, así que las etapas se veían completas y al final aparecían de golpe como bloqueantes.
# Ahora son parte del checklist de cada etapa (pendientes) y no se pueden dar por cumplidos a mano.
CAMPOS_DOCUMENTOS: dict[Etapa, dict[str, str]] = {
    Etapa.PRODUCTO: {
        "resumen": "Falta el resumen del producto (qué es, en 2 a 4 frases).",
        "contexto": "Falta el contexto: dónde y cuándo ocurre el problema.",
        "resultados_esperados": "Faltan los resultados esperados: cómo se sabrá que el producto cumple su propósito.",
        "casos_borde": "Faltan los casos borde: qué pasa cuando algo falla, falta o no está permitido.",
        # T117: sin requisitos los documentos salían con la tabla de RF y la matriz de trazabilidad vacías, y
        # como era un pendiente común se podía «aceptar a mano». Ahora es un dato que los documentos exigen.
        "requisitos_funcionales": "Falta al menos un requisito funcional.",
    },
    Etapa.DATOS: {"explicacion": "Falta la explicación general del modelo de datos."},
    Etapa.API: {"convenciones.ruta_base": "Falta la ruta base de la API en las convenciones (por ejemplo, /api)."},
    Etapa.FRONTEND: {"plataforma": "Falta la plataforma del frontend (web, móvil o escritorio)."},
    Etapa.PRUEBAS: {"casos": "Faltan las pruebas: cada requisito necesita pruebas que verifiquen sus criterios de aceptación."},
    Etapa.ARQUITECTURA: {
        "estructura_repositorio": "Falta la estructura del repositorio: las carpetas y archivos principales y qué va en cada uno.",
        "stack": "Falta el stack: tecnología, versión y librerías principales de cada capa.",
        "base_datos": "Falta la tecnología de la base de datos.",
        "backend": "Falta la tecnología del backend.",
        "frontend": "Falta la tecnología del frontend.",
        "comunicacion": "Falta describir cómo se comunican los componentes.",
        "autorizacion": "Falta definir cómo el backend decide los permisos (autorización).",
        "seguridad": "Faltan las medidas de seguridad (HTTPS, secretos, CORS, límites de uso, validación).",
        "detalle_componentes": "Falta el diseño interno de los componentes (capas, manejo de errores, tareas programadas).",
        "variables_entorno": "Faltan las variables de entorno.",
        "ambientes": "Faltan los ambientes (desarrollo, pruebas, producción).",
        "pruebas": "Falta cómo se automatizan las pruebas (herramienta, carpeta y comando para correrlas).",
    },
}


TEXTO_ACCESO = "Falta cómo se obtienen los datos de «{nombre}» (API oficial, archivo público, lectura de su sitio, permiso)."
# Pendientes que nunca se dan por resueltos a mano (T117): sin ellos, los documentos salen sin lo esencial.
FRAGMENTOS_OBLIGATORIOS = ("no tiene criterios de aceptación", "Falta cómo se obtienen los datos de")


def es_obligatorio(texto: str) -> bool:
    return any(f in texto for f in FRAGMENTOS_OBLIGATORIOS)


def valor_campo(artefacto: dict, ruta: str):
    """Valor de un campo del artefacto; `ruta` puede ser anidada, como 'convenciones.ruta_base'."""
    actual = artefacto
    for parte in ruta.split("."):
        if not isinstance(actual, dict):
            return None
        actual = actual.get(parte)
    return actual


# T182: el caso Salud Familiar exige pruebas unitarias, de integración y funcionales, y la corrida terminó con 199
# unitarias, 285 funcionales y 0 de integración (las que cruzaban componentes estaban rotuladas como funcionales).
TEXTO_SIN_INTEGRACION = (
    "No hay pruebas de integración: marca como «integracion» (o agrega) las que comprueban que la API, la base de "
    "datos, los archivos o las tareas programadas cooperan (recurso ajeno pedido directo a la API, archivo privado, "
    "dos ediciones de la misma versión, reinicio de una tarea programada, reintento sin duplicar)."
)
TEXTO_SIN_HORA_BASE = "Falta la hora base de las pruebas: una sola hora simulada (ISO 8601 con zona) de la que parten todas."
MIN_PRUEBAS_PARA_INTEGRACION = 10


def faltas_de_integracion(proyecto: Proyecto) -> list[str]:
    pruebas = proyecto.artefacto(Etapa.PRUEBAS)
    faltas: list[str] = []
    if len(pruebas.casos) >= MIN_PRUEBAS_PARA_INTEGRACION and not any(c.tipo == "integracion" for c in pruebas.casos):
        faltas.append(TEXTO_SIN_INTEGRACION)
    if pruebas.casos and not (pruebas.hora_base or "").strip():
        faltas.append(TEXTO_SIN_HORA_BASE)
    return faltas


# T184: el caso pide casos de uso (CU) ligados a los requisitos, y en la arquitectura los dispositivos y navegadores
# compatibles y el proceso de eliminación de datos. Son pendientes comunes: el equipo puede darlos por cumplidos.
TEXTO_SIN_CASOS_USO = (
    "Faltan los casos de uso (CU-01, CU-02…): actor, precondición, pasos por pantalla, resultado y los RF que cubre."
)
TEXTO_SIN_COMPATIBILIDAD = (
    "Falta la compatibilidad: dispositivos, sistemas y navegadores soportados con su versión mínima y sus limitaciones."
)
TEXTO_SIN_ELIMINACION = (
    "Falta la eliminación de datos: quién la pide y la ejecuta, qué pasa con los originales, los datos derivados, la "
    "auditoría y los respaldos, y en qué plazo."
)


def faltas_de_casos_uso(proyecto: Proyecto) -> list[str]:
    requisitos = [rf.id for rf in proyecto.artefacto(Etapa.PRODUCTO).requisitos_funcionales]
    casos = proyecto.artefacto(Etapa.FRONTEND).casos_uso
    if not requisitos:
        return []
    if not casos:
        return [TEXTO_SIN_CASOS_USO]
    cubiertos = {r.strip().upper() for c in casos for r in c.requisitos}
    sueltos = [r for r in requisitos if r.upper() not in cubiertos]
    if sueltos:
        return [f"Requisitos sin caso de uso: {', '.join(sueltos)}. Agrégalos a un CU existente o crea uno nuevo."]
    return []


def faltan_para_documentos(proyecto: Proyecto, etapa: Etapa) -> list[str]:
    """Textos de los datos que necesitan los documentos y que la etapa todavía no tiene."""
    artefacto = proyecto.etapas[etapa].artefacto
    return [
        texto
        for campo, texto in CAMPOS_DOCUMENTOS.get(etapa, {}).items()
        if valor_campo(artefacto, campo) in (None, "", [], {})
    ]


def checklist(proyecto: Proyecto, etapa: Etapa) -> list[str]:
    """Campos mínimos de cada etapa. Devuelve lo que falta."""
    faltas: list[str] = []
    if etapa == Etapa.PRODUCTO:
        p = proyecto.artefacto(etapa)
        if not p.nombre_producto:
            faltas.append("Falta el nombre del producto.")
        if not p.problema:
            faltas.append("Falta describir el problema.")
        if not p.usuarios:
            faltas.append("Falta al menos un tipo de usuario.")
        if not p.plataformas:
            faltas.append("Faltan las plataformas.")
        if not p.mvp_incluye:
            faltas.append("Falta lo que incluye el MVP.")
        if not p.mvp_excluye:
            faltas.append("Falta lo que queda fuera del MVP.")
        if not p.recorrido_principal:
            faltas.append("Falta el recorrido principal.")
        # «Falta al menos un requisito funcional.» sale de CAMPOS_DOCUMENTOS (T117).
        for rf in p.requisitos_funcionales:
            if not rf.criterios_aceptacion:
                faltas.append(f"{rf.id} no tiene criterios de aceptación.")
        # T117: sin saber cómo se obtienen los datos de una fuente externa, nadie puede construir la conexión.
        for integracion in p.integraciones:
            if not (integracion.acceso or "").strip():
                faltas.append(TEXTO_ACCESO.format(nombre=integracion.nombre))
    elif etapa == Etapa.DATOS:
        d = proyecto.artefacto(etapa)
        if not d.entidades:
            faltas.append("Falta al menos una entidad.")
        if not d.motor:
            faltas.append("Falta el motor de base de datos.")
    elif etapa == Etapa.API:
        a = proyecto.artefacto(etapa)
        if not a.endpoints:
            faltas.append("Falta al menos un endpoint.")
        if not a.convenciones.formato_error:
            faltas.append("Falta el formato de error en las convenciones.")
        if not a.convenciones.autenticacion:
            faltas.append("Falta indicar la autenticación en las convenciones (o por qué no aplica).")
    elif etapa == Etapa.FRONTEND:
        f = proyecto.artefacto(etapa)
        if not f.pantallas:
            faltas.append("Falta al menos una pantalla.")
        if len(f.pantallas) > 1 and not f.navegacion:
            faltas.append("Falta la navegación entre pantallas.")
        for pantalla in f.pantallas:
            # T79: el boceto de cada pantalla se dibuja con sus componentes; sin ellos queda vacío.
            if not pantalla.componentes and not pantalla.wireframe:
                faltas.append(f"{pantalla.id} no tiene componentes: sin ellos su boceto queda vacío.")
        faltas.extend(faltas_de_casos_uso(proyecto))
    elif etapa == Etapa.PRUEBAS:
        # T94: cobertura. Cada requisito con pruebas para todos sus criterios y al menos un caso borde o de
        # error (no solo el ejemplo feliz), y cada regla y caso borde de Producto con su prueba.
        from ideator.orquestador.origen import faltas_de_cobertura

        if not proyecto.artefacto(etapa).enfoque:
            faltas.append("Falta el enfoque: qué se cubre con pruebas unitarias y qué con funcionales.")
        if proyecto.artefacto(etapa).casos:
            faltas.extend(faltas_de_cobertura(proyecto))
        faltas.extend(faltas_de_integracion(proyecto))
    elif etapa == Etapa.ARQUITECTURA:
        ar = proyecto.artefacto(etapa)
        if not ar.arquitectura_base:
            faltas.append("Falta elegir la arquitectura base.")
        if not ar.justificacion:
            faltas.append("Falta la justificación de la arquitectura.")
        if not ar.autenticacion:
            faltas.append("Falta definir la autenticación (o por qué no aplica).")
        if not ar.despliegue:
            faltas.append("Faltan los servicios de despliegue.")
        if not ar.observabilidad:
            faltas.append("Falta la observabilidad.")
        if not ar.compatibilidad:
            faltas.append(TEXTO_SIN_COMPATIBILIDAD)
        if not ar.eliminacion_datos:
            faltas.append(TEXTO_SIN_ELIMINACION)
    faltas.extend(faltan_para_documentos(proyecto, etapa))
    return faltas


# Etapas cuyos errores de consistencia no se dan por cumplidos a mano (T136). Caso real (TaskFlow AI, 22-11):
# las pantallas usaban EP-02 y EP-03, que no existían, y el compose tenía imágenes inexistentes; el equipo
# los marcó como cumplidos y la IA implementadora recibió una API con 1 endpoint para 9 pantallas. Un error
# de consistencia es algo que impide construir el programa: se corrige pidiéndoselo al Constructor.
# (Pruebas queda fuera: sus errores son de citas y cobertura, y ya tienen su propia regla.)
ETAPAS_ERRORES_OBLIGATORIOS = {Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.ARQUITECTURA}


def no_se_aceptan_a_mano(proyecto: Proyecto, etapa: Etapa) -> set[str]:
    """Pendientes de la etapa que nunca se dan por cumplidos a mano."""
    textos = set(faltan_para_documentos(proyecto, etapa))
    textos.update(t for t in checklist(proyecto, etapa) if es_obligatorio(t))
    if etapa in ETAPAS_ERRORES_OBLIGATORIOS:
        textos.update(
            p.descripcion for p in verificar_etapa(proyecto, etapa)
            # T141: el aviso de una elección sin aplicar se puede dar por cumplido (la cita pudo quedar a propósito).
            if p.severidad == "error" and not p.descripcion.startswith(AVISO_ELECCION)
        )
    return textos


def pendientes(proyecto: Proyecto, etapa: Etapa) -> list[str]:
    """Lo que falta completar en la etapa: no impide aprobarla, pero sí generar los documentos."""
    if etapa == Etapa.REVISION:
        return []
    faltas = checklist(proyecto, etapa)
    faltas.extend(p.descripcion for p in verificar_etapa(proyecto, etapa) if p.severidad == "error")
    # T181: lo que dejaría dos respuestas para lo mismo en los .md (decisiones abiertas, umbrales con dos sentidos,
    # códigos HTTP que chocan, columnas que la API recibe y la base no tiene). Ver orquestador/vigencia.py.
    from ideator.orquestador.vigencia import pendientes_de

    faltas.extend(t for t in pendientes_de(proyecto, etapa) if t not in faltas)
    return faltas


def problemas_para_aprobar(proyecto: Proyecto, etapa: Etapa) -> list[str]:
    """Lo que impide aprobar la etapa. Los pendientes (ver `pendientes`) no están aquí."""
    problemas: list[str] = []
    estado = proyecto.estado(etapa)
    if estado not in (EstadoEtapa.EN_CURSO, EstadoEtapa.DESACTUALIZADA):
        return [f"La etapa {NOMBRES_ETAPA[etapa]} está {estado.value}; no se puede aprobar."]
    for anterior in ORDEN_ETAPAS[: ORDEN_ETAPAS.index(etapa)]:
        if proyecto.estado(anterior) != EstadoEtapa.APROBADA:
            problemas.append(f"Primero hay que aprobar la etapa {NOMBRES_ETAPA[anterior]}.")
    for pregunta in proyecto.preguntas_abiertas(etapa, solo_bloqueantes=True):
        problemas.append(f"Pregunta bloqueante abierta {pregunta.id}: {pregunta.texto}")
    return problemas
