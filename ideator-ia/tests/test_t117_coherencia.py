"""T117: los documentos tienen que servir para que otra IA construya el producto.

Nace de la evaluación (21-11) de los tres .md de una corrida real que una IA implementadora (ChatGPT) tomó
para armar el programa: requisitos vacíos, ejemplos JSON cortados, un docker-compose que no arrancaba, una
prueba que contradecía su regla, tablas de usuarios en un producto «sin cuentas». Estas pruebas no usan el caso
de farmacias: los rubros son una peluquería, una biblioteca y una app de gastos (sin sobreajuste).
"""

import copy
import re

import pytest

from ideator.esquemas.artefactos import ArtefactoArquitectura, ArtefactoPruebas, CasoPrueba
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.exportar import arbol_repositorio, renderizar
from ideator.orquestador import cobertura, coherencia, verificar_etapa
from ideator.orquestador.compuertas import checklist, es_obligatorio, pendientes
from ideator.orquestador.lenguaje import supuesto_de_pregunta
from ideator.preparacion import cerrar_con_supuestos, problemas_para_generar

from conftest import API, ARQUITECTURA, DATOS, FRONTEND, PRODUCTO, PRUEBAS


def _errores(problemas):
    return [p.descripcion for p in problemas if p.severidad == "error"]


def _guardar(proyecto, etapa, artefacto):
    proyecto.guardar_artefacto(etapa, artefacto, "prueba")


# ---------------------------------------------------------------------------
# 1. Sin requisitos no se generan documentos
# ---------------------------------------------------------------------------


def test_sin_requisitos_es_un_dato_que_los_documentos_exigen(proyecto_completo):
    _guardar(proyecto_completo, Etapa.PRODUCTO, dict(copy.deepcopy(PRODUCTO), requisitos_funcionales=[]))
    faltas = checklist(proyecto_completo, Etapa.PRODUCTO)
    assert faltas.count("Falta al menos un requisito funcional.") == 1  # una sola vez, no dos
    # y no se puede dar por resuelto a mano
    problemas = problemas_para_generar(proyecto_completo, forzar=True, aceptados={"Falta al menos un requisito funcional."})
    assert "Pendiente de Producto: Falta al menos un requisito funcional." in problemas


def test_requisito_sin_criterios_ni_fuente_sin_acceso_no_se_aceptan_a_mano(proyecto_completo):
    producto = copy.deepcopy(PRODUCTO)
    producto["requisitos_funcionales"][0]["criterios_aceptacion"] = []
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    texto = "RF-01 no tiene criterios de aceptación."
    assert es_obligatorio(texto)
    assert f"Pendiente de Producto: {texto}" in problemas_para_generar(proyecto_completo, forzar=True, aceptados={texto})


def test_un_endpoint_que_cita_texto_libre_es_un_error_aunque_no_haya_requisitos(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["requisitos"] = ["Regla de 12h: ocultar datos viejos"]
    _guardar(proyecto_completo, Etapa.API, api)
    assert any("Regla de 12h" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.API)))
    # con Producto sin requisitos, ya no se apaga la comprobación
    _guardar(proyecto_completo, Etapa.PRODUCTO, dict(copy.deepcopy(PRODUCTO), requisitos_funcionales=[]))
    api["endpoints"][0]["requisitos"] = ["RF-01"]
    _guardar(proyecto_completo, Etapa.API, api)
    assert any("RF-01" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.API)))


def test_un_endpoint_puede_citar_reglas_y_casos_borde(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["requisitos"] = ["RF-01", "RN-01", "CB-01"]
    _guardar(proyecto_completo, Etapa.API, api)
    assert _errores(verificar_etapa(proyecto_completo, Etapa.API)) == []


# ---------------------------------------------------------------------------
# 2. Ejemplos JSON completos
# ---------------------------------------------------------------------------


def test_un_ejemplo_cortado_es_un_error_y_no_sale_en_el_documento(proyecto_completo, tmp_path):
    api = copy.deepcopy(API)
    api["endpoints"][0]["respuestas"][1]["ejemplo"] = '{ "error": '
    api["endpoints"][1]["respuestas"][0]["ejemplo"] = '{ "id": 7, "nombre": "Centro" }'
    _guardar(proyecto_completo, Etapa.API, api)
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.API))
    assert any("EP-01" in e and "no es un JSON completo" in e and "422" in e for e in errores)
    assert not any("EP-02" in e for e in errores)
    texto = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert '{ "error": \n' not in texto and '"error": ```' not in texto
    assert '{ "id": 7, "nombre": "Centro" }' in texto


def test_cuerpo_de_solicitud_cortado(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["cuerpo_ejemplo"] = '{"nombre": "Ana", "items": ['
    _guardar(proyecto_completo, Etapa.API, api)
    assert any("cuerpo de la solicitud" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.API)))


# ---------------------------------------------------------------------------
# 3. El docker-compose se comprueba
# ---------------------------------------------------------------------------


def _arq(**cambios):
    arq = copy.deepcopy(ARQUITECTURA)
    arq.update(cambios)
    return ArtefactoArquitectura.model_validate(arq)


def test_la_arquitectura_de_la_base_no_tiene_errores_de_servicios():
    assert coherencia.problemas_servicios(_arq()) == []


@pytest.mark.parametrize(
    "servicio, fragmento",
    [
        ({"nombre": "api", "imagen": "fastapi:latest"}, "no es una imagen de Docker publicada"),
        ({"nombre": "worker", "imagen": "python:3.12-slim", "comando": "python scripts/tarea.py"}, "no trae el código"),
        ({"nombre": "web", "imagen": "nginx:1.27", "comando": "# arranca solo"}, "comentario"),
        ({"nombre": "web", "imagen": "nginx:1.27", "volumenes": ["datos"]}, "no dice dónde se monta"),
        ({"nombre": "api", "imagen": "build app", "volumenes": ["postgres_data:/datos"]}, "es de la base de datos"),
        ({"nombre": "web", "imagen": "nginx:1.27", "puertos": ["http"]}, "no es válido"),
        ({"nombre": "tarea", "imagen": "python:3.12-slim", "volumenes": ["./src:/src"], "health_check": "curl http://localhost:8001/health"}, "no trae"),
        ({"nombre": "web", "imagen": "nginx:1.27", "health_check": "pg_isready -h localhost"}, "no es una base PostgreSQL"),
    ],
)
def test_servicios_que_no_arrancan(servicio, fragmento):
    arq = copy.deepcopy(ARQUITECTURA)
    arq["despliegue"] = [*arq["despliegue"], servicio]
    textos = [t for _, t in coherencia.problemas_servicios(ArtefactoArquitectura.model_validate(arq))]
    assert any(fragmento in t for t in textos), textos


def test_una_base_sin_su_clave_no_arranca():
    arq = copy.deepcopy(ARQUITECTURA)
    arq["variables_entorno"] = [v for v in arq["variables_entorno"] if v["nombre"] != "POSTGRES_PASSWORD"]
    textos = [t for _, t in coherencia.problemas_servicios(ArtefactoArquitectura.model_validate(arq))]
    assert any("POSTGRES_PASSWORD" in t for t in textos)


def test_puerto_sin_dos_puntos_se_publica_igual():
    assert coherencia.puertos_publicados(["8000", "443:443", "5432 (interno)"]) == ["8000:8000", "443:443", "5432 (interno)"]


def test_el_compose_no_trae_comentarios_como_comando_y_publica_el_puerto(proyecto_completo):
    arq = copy.deepcopy(ARQUITECTURA)
    arq["despliegue"][0]["puertos"] = ["8000"]
    arq["despliegue"][1]["comando"] = "# arranca solo"
    _guardar(proyecto_completo, Etapa.ARQUITECTURA, arq)
    texto = renderizar(proyecto_completo)["arquitectura.md"]
    compose = texto.split("```yaml")[1].split("```")[0]
    assert '"8000:8000"' in compose
    assert "command" not in compose.split("db:")[1]
    assert "Úsalo tal cual" not in texto


# ---------------------------------------------------------------------------
# 4. Cada prueba de borde muestra su cuenta y la cuenta es cierta
# ---------------------------------------------------------------------------


def _caso(**cambios):
    datos = {
        "id": "PR-09", "nombre": "Reserva vencida", "tipo": "funcional", "clase": "borde", "origen": "RN-02",
        "cita": "Una reserva sin confirmar durante más de 30 minutos se cancela", "componente": "EP-02",
        "dado": "Reserva creada a las 10:00, hora simulada 10:20", "cuando": "Se consulta", "entonces": "Sigue activa",
    }
    datos.update(cambios)
    return CasoPrueba.model_validate(datos)


def test_una_prueba_de_borde_con_numero_necesita_su_calculo():
    textos = [t for _, t in coherencia.problemas_calculo(_caso())]
    assert any("no trae el cálculo" in t for t in textos)


def test_una_cuenta_verdadera_pasa():
    assert coherencia.problemas_calculo(_caso(calculo="10:20 − 10:00 = 20 min; 20 min < 30 min → activa")) == []


def test_una_cuenta_falsa_se_rechaza():
    """El caso que motivó T117: 14:00 frente a las 20:00 son 6 h, y la prueba decía «más de 12»."""
    caso = _caso(calculo="20:00 − 14:00 = 6 h; 6 h > 12 h → oculta", cita="Los datos de más de 12 horas se ocultan")
    textos = [t for _, t in coherencia.problemas_calculo(caso)]
    assert any("es falso" in t and "6 h > 12 h" in t for t in textos)


def test_una_resta_mal_hecha_se_rechaza():
    caso = _caso(calculo="10:20 − 10:00 = 40 min; 40 min > 30 min → vence")
    assert any("la resta da" in t for _, t in coherencia.problemas_calculo(caso))


def test_el_calculo_debe_usar_el_numero_de_la_regla():
    caso = _caso(calculo="10:20 − 10:00 = 20 min; 20 min < 60 min → activa")
    assert any("no usa el número de la regla" in t for _, t in coherencia.problemas_calculo(caso))


def test_comparar_horas_con_minutos_convierte_las_unidades():
    assert coherencia.calculo_falso("90 min < 2 h") is None
    assert coherencia.calculo_falso("150 min < 2 h") == "150 min < 2 h"


def test_sin_numero_en_la_regla_o_sin_borde_no_pide_calculo():
    assert coherencia.problemas_calculo(_caso(cita="La reserva se cancela si el cliente no llega")) == []
    assert coherencia.problemas_calculo(_caso(clase="normal")) == []


def test_clase_permiso_solo_para_un_rechazo_por_permiso():
    """Caso real: un conflicto 409 estaba clasificado como «permiso»."""
    assert coherencia.problemas_clase(_caso(clase="permiso", entonces="Devuelve 409 porque ya existe"))
    assert coherencia.problemas_clase(_caso(clase="permiso", entonces="Responde 403 al rol sin permiso")) == []
    assert coherencia.problemas_clase(_caso(clase="error", entonces="Devuelve 409")) == []


def test_las_pruebas_del_proyecto_se_revisan_en_la_etapa(proyecto_completo):
    pruebas = copy.deepcopy(PRUEBAS)
    pruebas["casos"][1]["calculo"] = "2 < 3 → no sugiere; 3 < 2 → sí"
    pruebas["casos"][3]["clase"] = "permiso"
    _guardar(proyecto_completo, Etapa.PRUEBAS, pruebas)
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.PRUEBAS))
    assert any("PR-02 es falso" in e or "El cálculo de PR-02 es falso" in e for e in errores)
    assert any("PR-04 es de clase «permiso»" in e for e in errores)


def test_el_documento_de_pruebas_muestra_el_calculo(proyecto_completo):
    texto = renderizar(proyecto_completo)["pruebas.md"]
    assert "<br>**Cálculo:** 'pa' tiene 2 caracteres; 2 < 3 → no sugiere |" in texto  # T185: dentro de la tabla
    assert "ninguna prueba es inventada" not in texto
    assert "gana la especificación" in texto


# ---------------------------------------------------------------------------
# 5. Lo técnico no contradice el alcance de Producto
# ---------------------------------------------------------------------------

RUBROS = {
    "peluqueria": {"mvp_excluye": ["Cuentas de usuario"], "tabla": "cliente_cuenta", "ruta": "/api/v1/clientes/mi-cuenta"},
    "biblioteca": {"mvp_excluye": ["Registro de socios"], "tabla": "perfil_socio", "ruta": "/api/v1/perfil"},
    "gastos": {"restricciones": ["No hay inicio de sesión"], "tabla": "user_gastos", "ruta": "/api/v1/usuario/ajustes"},
}


def _con_alcance(rubro):
    producto = copy.deepcopy(PRODUCTO)
    producto["mvp_excluye"] = RUBROS[rubro].get("mvp_excluye", ["Compras en la app"])
    producto["restricciones"] = RUBROS[rubro].get("restricciones", ["Solo RM"])
    datos = copy.deepcopy(DATOS)
    datos["entidades"].append({"nombre": RUBROS[rubro]["tabla"], "atributos": [{"nombre": "id", "tipo": "BIGINT", "pk": True}]})
    api = copy.deepcopy(API)
    api["endpoints"].append({
        "id": "EP-03", "metodo": "GET", "ruta": RUBROS[rubro]["ruta"], "descripcion": "Datos propios",
        "requisitos": ["RF-01"], "entidades": ["cadena"], "respuestas": [{"codigo": 200, "cuando": "Siempre"}],
    })
    return producto, datos, api


@pytest.mark.parametrize("rubro", list(RUBROS))
def test_sin_cuentas_marca_tablas_y_endpoints_de_usuario(proyecto_completo, rubro):
    producto, datos, api = _con_alcance(rubro)
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    _guardar(proyecto_completo, Etapa.DATOS, datos)
    _guardar(proyecto_completo, Etapa.API, api)
    assert any(RUBROS[rubro]["tabla"] in e and "Producto dice" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.DATOS)))
    assert any("EP-03" in e and "Producto dice" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.API)))


def test_si_producto_no_dice_sin_cuentas_no_se_marca_nada(proyecto_completo):
    producto = copy.deepcopy(PRODUCTO)  # el producto del conjunto de pruebas es anónimo: aquí sí hay socios con cuenta
    producto["usuarios"] = [{"id": "U-01", "nombre": "Socio", "descripcion": "Entra con su cuenta", "objetivos": ["Pedir libros"]}]
    _, datos, api = _con_alcance("biblioteca")
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    _guardar(proyecto_completo, Etapa.DATOS, datos)
    _guardar(proyecto_completo, Etapa.API, api)
    assert not any("Producto dice" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.DATOS)))
    assert not any("Producto dice" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.API)))


def test_una_pantalla_de_inicio_de_sesion_sobra_sin_cuentas(proyecto_completo):
    producto, _, _ = _con_alcance("peluqueria")
    frontend = copy.deepcopy(FRONTEND)
    frontend["pantallas"].append({"id": "PANT-03", "nombre": "Inicio de sesión", "componentes": ["Campo de correo"]})
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    _guardar(proyecto_completo, Etapa.FRONTEND, frontend)
    assert any("PANT-03" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.FRONTEND)))


def test_un_dato_que_el_equipo_dijo_que_no_se_guarda(proyecto_completo):
    producto = copy.deepcopy(PRODUCTO)
    producto["restricciones"] = ["No quiero guardar la ubicación de nadie en el servidor"]
    datos = copy.deepcopy(DATOS)  # sucursal tiene «latitud»: es un dato del lugar, no de la persona
    datos["entidades"].append({"nombre": "visita", "atributos": [
        {"nombre": "id", "tipo": "BIGINT", "pk": True}, {"nombre": "ubicacion_gps", "tipo": "TEXT"},
    ]})
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    _guardar(proyecto_completo, Etapa.DATOS, datos)
    errores = _errores(verificar_etapa(proyecto_completo, Etapa.DATOS))
    assert any("no se guarda ubicacion" in e and "visita" in e for e in errores)


def test_endpoint_sin_requisito_y_tabla_sin_uso_son_advertencias(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][0]["requisitos"] = []
    _guardar(proyecto_completo, Etapa.API, api)
    advertencias = [p.descripcion for p in verificar_etapa(proyecto_completo, Etapa.API) if p.severidad == "advertencia"]
    assert any("EP-01 no cita ningún requisito" in a for a in advertencias)


def test_arquitectura_con_autenticacion_real_choca_con_sin_cuentas(proyecto_completo):
    producto, _, _ = _con_alcance("biblioteca")
    arq = copy.deepcopy(ARQUITECTURA)
    arq["autenticacion"] = "JWT con inicio de sesión de socios"
    _guardar(proyecto_completo, Etapa.PRODUCTO, producto)
    _guardar(proyecto_completo, Etapa.ARQUITECTURA, arq)
    assert any("autenticación real" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.ARQUITECTURA)))


# ---------------------------------------------------------------------------
# 6 y 8. Supuestos por sección y respuestas del equipo
# ---------------------------------------------------------------------------


def test_cada_documento_lleva_solo_sus_supuestos(proyecto_completo):
    proyecto_completo.agregar_supuesto(Etapa.DATOS, "Los precios se guardan en pesos enteros.")
    proyecto_completo.agregar_supuesto(Etapa.ARQUITECTURA, "Se usa Caddy como proxy.")
    proyecto_completo.agregar_supuesto(Etapa.PRUEBAS, "La hora actual simulada de las pruebas es 2030-01-01 20:00.")
    docs = renderizar(proyecto_completo)
    spec = docs["especificacion-producto.md"]
    assert "Los precios se guardan en pesos enteros." in spec
    assert "Se usa Caddy como proxy." not in spec
    assert "hora actual simulada" not in spec
    assert "Se usa Caddy como proxy." in docs["arquitectura.md"]
    assert "La hora actual simulada de las pruebas" in docs["pruebas.md"]
    assert "## 5. Supuestos de las pruebas" in docs["pruebas.md"]


def test_una_pregunta_sin_respuesta_es_un_supuesto_no_una_decision(proyecto_completo):
    pregunta = proyecto_completo.agregar_pregunta(
        etapa=Etapa.REVISION, texto="¿Qué mensaje se muestra cuando no hay resultados?", origen="preparacion",
        bloqueante=False, sugerencia="Un mensaje corto que invite a revisar lo escrito",
    )
    cerrar_con_supuestos(proyecto_completo)
    spec = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "Supuestos tomados al generar (el equipo no respondió estas preguntas)" in spec
    assert "Sin respuesta del equipo a «qué mensaje se muestra cuando no hay resultados»" in spec
    assert "Decisiones tomadas en la revisión final" not in spec  # nadie decidió nada
    assert "?" not in re.search(r"Sin respuesta del equipo a «([^»]+)»", spec).group(1)
    assert pregunta.estado == EstadoPregunta.DESCARTADA


def test_una_respuesta_real_es_una_decision_y_va_al_anexo(proyecto_completo):
    pregunta = proyecto_completo.agregar_pregunta(
        etapa=Etapa.REVISION, texto="¿Se cobra por reservar?", origen="preparacion", bloqueante=False,
    )
    pregunta.estado = EstadoPregunta.RESPONDIDA
    pregunta.respuesta = "No, reservar es gratis."
    spec = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "¿Se cobra por reservar? → No, reservar es gratis." in spec
    assert f"## 16. Decisiones del equipo" in spec  # T180
    assert f"**{pregunta.id}** · ¿Se cobra por reservar? → No, reservar es gratis." in spec
    assert "Los códigos P-0xx" in spec


def test_el_supuesto_de_una_pregunta_no_repite_la_pregunta():
    texto = supuesto_de_pregunta("¿Cuánto dura una reserva?", None, ["30 minutos", "1 hora"])
    assert texto == "Sin respuesta del equipo a «cuánto dura una reserva». Se asume: 30 minutos."


def test_la_especificacion_dice_que_gana_la_decision_final(proyecto_completo):
    spec = renderizar(proyecto_completo)["especificacion-producto.md"]
    # T180: la regla se invirtió. Antes «gana la sección 15» (los supuestos) y ahí quedaban los obsoletos.
    assert "gana la decisión de la sección 15" not in spec
    assert "Un supuesto nunca anula el cuerpo ni una decisión" in spec
    assert "adaptador con los datos de ejemplo" in spec


# ---------------------------------------------------------------------------
# 9. Estructura del repositorio, stack y versiones
# ---------------------------------------------------------------------------


def test_la_estructura_antigua_en_texto_pasa_a_lista():
    arq = ArtefactoArquitectura.model_validate({"estructura_repositorio": "app/ — API\nmobile/ — App\n  tests/: pruebas"})
    assert [(r.ruta, r.proposito) for r in arq.estructura_repositorio] == [("app/", "API"), ("mobile/", "App"), ("tests/", "pruebas")]


def test_el_arbol_se_dibuja_con_carpetas_y_propositos():
    arq = ArtefactoArquitectura.model_validate({"estructura_repositorio": [
        {"ruta": "app/", "proposito": "API"}, {"ruta": "app/main.py", "proposito": "Entrada"}, {"ruta": "docker-compose.yml"},
    ]})
    arbol = arbol_repositorio(arq.estructura_repositorio)
    assert arbol.splitlines()[0] == "./"
    assert re.search(r"├── app/\s+# API", arbol)
    assert re.search(r"│   └── main\.py\s+# Entrada", arbol)
    assert "└── docker-compose.yml" in arbol


def test_el_documento_trae_el_arbol_no_una_frase(proyecto_completo):
    texto = renderizar(proyecto_completo)["arquitectura.md"]
    assert "├── backend/" in texto or "└── backend/" in texto
    assert "Dockerfile.api" in texto


def test_sin_estructura_es_un_pendiente_obligatorio(proyecto_completo):
    _guardar(proyecto_completo, Etapa.ARQUITECTURA, dict(copy.deepcopy(ARQUITECTURA), estructura_repositorio=[]))
    assert any("estructura del repositorio" in f for f in pendientes(proyecto_completo, Etapa.ARQUITECTURA))
    assert any("estructura del repositorio" in p for p in problemas_para_generar(proyecto_completo, forzar=True))


def test_un_servicio_con_build_debe_tener_su_carpeta():
    arq = copy.deepcopy(ARQUITECTURA)
    arq["estructura_repositorio"] = [{"ruta": "mobile/", "proposito": "App"}]
    textos = [t for _, t in coherencia.problemas_estructura(ArtefactoArquitectura.model_validate(arq))]
    assert any("backend" in t for t in textos)


def test_el_stack_necesita_una_fila_por_capa():
    arq = copy.deepcopy(ARQUITECTURA)
    arq["stack"] = [arq["stack"][0]]  # solo Backend
    textos = [t for _, t in coherencia.problemas_stack(ArtefactoArquitectura.model_validate(arq))]
    assert any("«Base de datos»" in t for t in textos)
    assert any("«Frontend»" in t for t in textos)
    assert any("«Pruebas»" in t for t in textos)
    assert not any("«Backend»" in t for t in textos)


def test_versiones_que_no_se_pueden_instalar_juntas():
    arq = copy.deepcopy(ARQUITECTURA)
    arq["frontend"] = "React Native con Expo SDK 50"
    arq["stack"][2] = {"capa": "App móvil", "tecnologia": "React Native", "version": "0.74.x"}
    textos = [t for _, t in coherencia.problemas_stack(ArtefactoArquitectura.model_validate(arq))]
    assert any("Expo SDK 50 trae React Native 0.73, no 0.74" in t for t in textos)
    arq["stack"][2]["version"] = "0.73.x"
    assert coherencia.problemas_stack(ArtefactoArquitectura.model_validate(arq)) == []


# ---------------------------------------------------------------------------
# 10. Pruebas y arquitectura no se contradicen
# ---------------------------------------------------------------------------


def test_prueba_que_supone_consulta_en_vivo_con_un_proceso_programado():
    arq = copy.deepcopy(ARQUITECTURA)
    arq["componentes"].append({"nombre": "extractor", "tecnologia": "Python", "responsabilidad": "Proceso programado que consulta las fuentes cada hora"})
    arq = ArtefactoArquitectura.model_validate(arq)
    pruebas = ArtefactoPruebas.model_validate(PRUEBAS)
    caso = _caso(clase="error", componente="EP-01", dado="La fuente externa devuelve error 500", cuando="El usuario busca")
    api = coherencia.ArtefactoApi.model_validate(API)
    textos = [t for _, t in coherencia.cruces_con_pruebas_y_api(arq, api, [*pruebas.casos, caso])]
    assert any("PR-09" in t and "proceso programado" in t for t in textos)
    # sin proceso programado no hay nada que cruzar
    assert coherencia.cruces_con_pruebas_y_api(ArtefactoArquitectura.model_validate(ARQUITECTURA), api, [caso]) == []


# ---------------------------------------------------------------------------
# 11. Los datos de prueba caben en el modelo
# ---------------------------------------------------------------------------


def _datos_modelo(extra_atributos=None):
    datos = copy.deepcopy(DATOS)
    datos["entidades"][0]["atributos"] += extra_atributos or []
    return coherencia.ArtefactoDatos.model_validate(datos)


def _conjunto(entidad, registros, nombre="ejemplo"):
    from ideator.esquemas.artefactos import ConjuntoDatos
    import json

    return ConjuntoDatos(nombre=nombre, entidad=entidad, registros=json.dumps(registros))


def test_id_uuid_que_no_es_uuid():
    datos = coherencia.ArtefactoDatos.model_validate({"entidades": [
        {"nombre": "libro", "atributos": [{"nombre": "id", "tipo": "UUID", "pk": True}]},
    ]})
    malos = coherencia.problemas_datos_prueba(datos, [_conjunto("libro", [{"id": "lib-001"}])])
    buenos = coherencia.problemas_datos_prueba(datos, [_conjunto("libro", [{"id": "11111111-1111-4111-8111-111111111111"}])])
    assert any("es UUID pero trae «lib-001»" in t for _, t in malos)
    assert buenos == []


def test_valor_fuera_de_los_permitidos():
    datos = coherencia.ArtefactoDatos.model_validate({"entidades": [{
        "nombre": "turno", "restricciones": ["estado debe ser 'abierto', 'cerrado' o 'cancelado'. cantidad puede ser NULL."],
        "atributos": [{"nombre": "id", "tipo": "INTEGER", "pk": True}, {"nombre": "estado", "tipo": "VARCHAR(10)"}, {"nombre": "cantidad", "tipo": "INTEGER"}],
    }]})
    registros = [{"id": 1, "estado": "abierto", "cantidad": 3}, {"id": 2, "estado": "pendiente", "cantidad": 0}]
    textos = [t for _, t in coherencia.problemas_datos_prueba(datos, [_conjunto("turno", registros)])]
    assert len(textos) == 1 and "«pendiente»" in textos[0] and "estado" in textos[0]  # cantidad no queda restringida


def test_clave_foranea_sin_registro_destino():
    datos = coherencia.ArtefactoDatos.model_validate(DATOS)
    cadenas = _conjunto("cadena", [{"id": 1, "nombre": "Norte"}])
    sucursales = _conjunto("sucursal", [{"id": 10, "cadena_id": 1, "latitud": -33.4}, {"id": 11, "cadena_id": 9, "latitud": -33.5}], "sucursales")
    textos = [t for _, t in coherencia.problemas_datos_prueba(datos, [cadenas, sucursales])]
    assert len(textos) == 1 and "«9»" in textos[0] and "cadena" in textos[0]
    # si los datos de la tabla destino no están, no se inventa un error
    assert coherencia.problemas_datos_prueba(datos, [sucursales]) == []


def test_los_datos_de_prueba_del_proyecto_se_revisan_en_la_etapa(proyecto_completo):
    pruebas = copy.deepcopy(PRUEBAS)
    pruebas["datos_prueba"].append({
        "nombre": "sucursales", "entidad": "sucursal", "proposito": "demo",
        "registros": '[{"id": 1, "cadena_id": 99, "latitud": -33.4}]',
    })
    _guardar(proyecto_completo, Etapa.PRUEBAS, pruebas)
    assert any("«99»" in e for e in _errores(verificar_etapa(proyecto_completo, Etapa.PRUEBAS)))


# ---------------------------------------------------------------------------
# 12. Cómo se obtienen los datos de una fuente externa
# ---------------------------------------------------------------------------


def _producto_con_fuente(nombre="Registro civil", acceso=None):
    producto = copy.deepcopy(PRODUCTO)
    producto["integraciones"] = [{"nombre": nombre, "proposito": "Datos de las personas", "tipo": "sitio web", **({"acceso": acceso} if acceso else {})}]
    return producto


def test_una_fuente_sin_acceso_es_un_pendiente_obligatorio(proyecto_completo):
    _guardar(proyecto_completo, Etapa.PRODUCTO, _producto_con_fuente())
    texto = "Falta cómo se obtienen los datos de «Registro civil» (API oficial, archivo público, lectura de su sitio, permiso)."
    assert texto in checklist(proyecto_completo, Etapa.PRODUCTO)
    assert es_obligatorio(texto)
    _guardar(proyecto_completo, Etapa.PRODUCTO, _producto_con_fuente(acceso="Archivo público que se descarga cada noche"))
    assert texto not in checklist(proyecto_completo, Etapa.PRODUCTO)


def test_el_programa_pregunta_como_se_obtienen_los_datos_de_la_fuente(proyecto_completo):
    _guardar(proyecto_completo, Etapa.PRODUCTO, _producto_con_fuente("Tienda de la esquina"))
    falta = cobertura.siguiente_falta(proyecto_completo)
    assert falta is not None and falta.campo == "integraciones.Tienda de la esquina"
    assert "«Tienda de la esquina»" in falta.que_falta
    # T129: sin opciones fijas («Tiene una API oficial…»): las escribe la IA si calzan con el producto.
    pregunta = cobertura.agregar_pregunta(proyecto_completo, falta)
    assert pregunta.opciones == [] and cobertura.es_de_respaldo(pregunta, proyecto_completo)
    pregunta.estado, pregunta.respuesta = EstadoPregunta.RESPONDIDA, "No lo sé"
    # no se repite dos veces
    assert cobertura.siguiente_falta(proyecto_completo) is None


def test_la_especificacion_muestra_como_se_obtienen_los_datos(proyecto_completo):
    _guardar(proyecto_completo, Etapa.PRODUCTO, _producto_con_fuente(acceso="API oficial con permiso del registro"))
    spec = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "| Integración | Tipo | Propósito | Cómo se obtienen los datos |" in spec
    assert "API oficial con permiso del registro" in spec


# ---------------------------------------------------------------------------
# 13. Lo que encontró la corrida de 0 a 100 (T117, segunda parte)
#     Corrida con Claude como IA sobre el caso de farmacias; las pruebas usan una biblioteca y una app de gastos.
# ---------------------------------------------------------------------------

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos, Atributo, Entidad, Indice
from ideator.exportar import ddl_sql


def test_el_arbol_no_dibuja_un_dockerfile_como_carpeta():
    from ideator.esquemas.artefactos import RutaRepositorio

    arbol = arbol_repositorio([
        RutaRepositorio(ruta="api/", proposito="API"),
        RutaRepositorio(ruta="api/Dockerfile", proposito="Imagen"),
        RutaRepositorio(ruta="proxy/Caddyfile", proposito="Proxy"),
        RutaRepositorio(ruta="app/Makefile", proposito="Atajos"),
        RutaRepositorio(ruta="db/init", proposito="Scripts"),
        RutaRepositorio(ruta="db/init/01_esquema.sql", proposito="DDL"),
    ])
    assert "Dockerfile  " in arbol and "Dockerfile/" not in arbol
    assert "Caddyfile" in arbol and "Caddyfile/" not in arbol
    assert "Makefile/" not in arbol
    assert "init/" in arbol  # una carpeta sin barra pero con hijos sigue siendo carpeta


def _datos_biblioteca() -> ArtefactoDatos:
    return ArtefactoDatos(
        motor="PostgreSQL 16",
        extensiones=["pg_trgm"],
        entidades=[Entidad(
            nombre="libro",
            atributos=[
                Atributo(nombre="id", tipo="BIGINT", pk=True, default="IDENTITY"),
                Atributo(nombre="titulo", tipo="VARCHAR(200)", nulo=False),
                Atributo(nombre="activo", tipo="BOOLEAN", nulo=False, default="TRUE"),
            ],
            indices=[Indice(columnas=["titulo"], metodo="gin", operadores="gin_trgm_ops")],
        )],
    )


def test_el_ddl_declara_ids_generados_extensiones_e_indices_de_busqueda():
    ddl = ddl_sql(_datos_biblioteca())
    assert ddl.startswith("CREATE EXTENSION IF NOT EXISTS pg_trgm;")
    assert "id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" in ddl
    assert "DEFAULT IDENTITY" not in ddl
    assert "activo BOOLEAN NOT NULL DEFAULT TRUE" in ddl
    assert "USING gin (titulo gin_trgm_ops)" in ddl


def test_un_indice_normal_sigue_siendo_btree_sin_using():
    datos = _datos_biblioteca()
    datos.entidades[0].indices = [Indice(columnas=["titulo"])]
    assert "USING" not in ddl_sql(datos)


def _api_con_codigos() -> ArtefactoApi:
    return ArtefactoApi.model_validate({
        "endpoints": [{
            "id": "EP-01", "metodo": "GET", "ruta": "/libros", "descripcion": "Lista", "requisitos": ["RF-01"],
            "respuestas": [
                {"codigo": 200, "cuando": "ok"},
                {"codigo": 422, "cuando": "mal", "codigo_error": "PARAMETRO_INVALIDO"},
            ],
        }],
    })


def _caso_ep(**cambios) -> CasoPrueba:
    base = dict(id="PR-01", nombre="x", tipo="funcional", clase="error", origen="EP-01", cita="c", componente="EP-01",
                dado="d", cuando="w", entonces="422 con codigo PARAMETRO_INVALIDO")
    base.update(cambios)
    return CasoPrueba(**base)


def test_una_prueba_no_puede_esperar_un_codigo_de_error_que_la_api_no_documenta():
    api = _api_con_codigos()
    assert coherencia.problemas_codigos_de_error(api, [_caso_ep()]) == []
    malo = coherencia.problemas_codigos_de_error(api, [_caso_ep(entonces="422 con codigo TEXTO_MUY_LARGO")])
    assert malo and malo[0][0] == "error" and "TEXTO_MUY_LARGO" in malo[0][1]
    # «el codigo es X» también se lee, y los nombres de variables que no son códigos no molestan
    assert coherencia.problemas_codigos_de_error(api, [_caso_ep(entonces="falla; el codigo es OTRO_ERROR")])
    assert coherencia.problemas_codigos_de_error(api, [_caso_ep(entonces="usa LIMITE_POR_MINUTO del entorno")]) == []
    # una prueba que no es de un endpoint no se revisa
    assert coherencia.problemas_codigos_de_error(api, [_caso_ep(componente="PANT-01", entonces="codigo OTRO_ERROR")]) == []


def test_la_arquitectura_no_cita_un_rango_de_pruebas_que_ya_no_es_el_real():
    ar = ArtefactoArquitectura(pruebas=["Las pruebas PR-01 a PR-03 corren en cada push."])
    casos = [_caso_ep(id=f"PR-0{i}") for i in (1, 2, 3, 4, 5)]
    avisos = coherencia.problemas_citas_de_pruebas(ar, casos)
    assert avisos and "PR-05" in avisos[0][1]
    ok = ArtefactoArquitectura(pruebas=["Las pruebas PR-01 a PR-05 corren en cada push."])
    assert coherencia.problemas_citas_de_pruebas(ok, casos) == []
    inexistente = ArtefactoArquitectura(pruebas=["PR-09 se corre aparte."])
    assert any("PR-09" in t for _, t in coherencia.problemas_citas_de_pruebas(inexistente, casos))


def test_una_pregunta_cerrada_de_pasada_guarda_solo_lo_que_escribio_el_usuario():
    from ideator.orquestador.respaldo import sin_prefijo_de_respuesta

    assert sin_prefijo_de_respuesta("Respuesta a P-001 («¿Hay cuentas?»): No hay cuentas.") == "No hay cuentas."
    assert sin_prefijo_de_respuesta("Un mensaje libre") == "Un mensaje libre"


def test_un_proceso_programado_no_recibe_la_recomendacion_de_health_check(proyecto_completo):
    from ideator.esquemas.artefactos import ServicioDespliegue
    from ideator.preparacion.preparacion import vacios_estructurales

    ar = copy.deepcopy(ARQUITECTURA)
    ar["despliegue"] = [
        {"nombre": "worker", "imagen": "build ./worker", "puertos": [], "comando": "python -m worker"},
        {"nombre": "api", "imagen": "build ./api", "puertos": ["8000 (interno)"], "comando": "uvicorn app:app"},
    ]
    _guardar(proyecto_completo, Etapa.ARQUITECTURA, ar)
    textos = [v.descripcion for v in vacios_estructurales(proyecto_completo)]
    assert not any("«worker»" in t and "health check" in t for t in textos)
    assert any("«api»" in t and "health check" in t for t in textos)


# ---- 14. Lo que faltó al construir el programa solo desde los .md (vacíos G9 a G12) -----------------------
def test_pruebas_md_explica_datos_base_hora_simulada_y_base_de_pruebas():
    from pathlib import Path
    import ideator

    texto = (Path(ideator.__file__).parent / "plantillas" / "pruebas.md.j2").read_text(encoding="utf-8")
    assert "base común" in texto and "prepara esos datos por su cuenta" in texto
    assert "hora actual en una sola función" in texto
    assert "base distinta de la de desarrollo" in texto


def test_la_guia_de_arquitectura_pide_la_ip_real_tras_el_proxy_y_una_base_de_pruebas_aparte():
    from ideator.esquemas.comunes import Etapa
    from ideator.prompts.textos import ETAPAS

    guia = ETAPAS[Etapa.ARQUITECTURA]["guia"]
    assert "X-Forwarded-For" in guia and "compartirían un solo límite" in guia
    assert "_test" in guia and "nunca contra la base de la app" in guia
