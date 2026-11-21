import pytest

from ideator.esquemas.comunes import EstadoEtapa, EstadoPregunta, Etapa
from ideator.orquestador import ErrorIdeator

from conftest import completar_hasta


def test_turno_aplica_cambios_y_registra_preguntas(orquestador, proyecto, falso):
    falso.agregar(
        {
            "mensaje": "Registré el nombre.",
            "cambios": [{"campo": "nombre_producto", "respaldo": "Se llama Comparador", "valor": "Comparador"}],
            "preguntas_nuevas": [
                {"texto": "¿De dónde salen los precios?", "opciones": ["Sitios web", "Las farmacias"], "bloqueante": True}
            ],
            "supuestos_nuevos": ["Precios en CLP"],
        }
    )
    resultado = orquestador.turno("Se llama Comparador")
    assert proyecto.artefacto(Etapa.PRODUCTO).nombre_producto == "Comparador"
    assert resultado.campos_cambiados == ["nombre_producto"]
    assert resultado.preguntas_nuevas[0].id == "P-001"
    assert proyecto.supuestos[0].texto == "Precios en CLP"
    assert [m.rol for m in proyecto.mensajes] == ["usuario", "asistente"]


def test_pregunta_resuelta_queda_respondida(orquestador, proyecto, falso):
    falso.agregar(
        {"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Web o móvil?", "bloqueante": True}]},
        {"mensaje": "Móvil.", "cambios": [{"campo": "plataformas", "respaldo": "Android", "valor": ["Android"]}], "preguntas_resueltas": ["P-001"]},
    )
    orquestador.turno("Hola")
    orquestador.turno("Móvil, Android")
    pregunta = proyecto.pregunta("P-001")
    assert pregunta.estado == EstadoPregunta.RESPONDIDA
    assert "Android" in pregunta.respuesta


def test_json_invalido_se_reintenta(orquestador, proyecto, falso):
    falso.agregar("esto no es json", '```json\n{"mensaje": "Ahora sí"}\n```')
    resultado = orquestador.turno("Hola")
    assert resultado.mensaje == "Ahora sí"
    assert resultado.reintentos == 1
    # el segundo intento recibió el error
    assert "no se pudo usar" in falso.llamadas[1]["mensajes"][-1]["content"]


def test_campo_inexistente_se_descarta_sin_reintentar(orquestador, proyecto, falso):
    """T115: un cambio que no se puede aplicar ya no repite el turno entero (con un modelo local, minutos por
    intento). Se descarta con su motivo y el resto del turno se guarda."""
    falso.agregar(
        {"mensaje": "x", "cambios": [
            {"campo": "campo_inventado", "respaldo": "precios dispersos", "valor": 1},
            {"campo": "problema", "respaldo": "precios dispersos", "valor": "Precios dispersos"},
        ]},
    )
    resultado = orquestador.turno("Los precios dispersos")
    assert resultado.reintentos == 0 and len(falso.llamadas) == 1
    assert proyecto.artefacto(Etapa.PRODUCTO).problema == "Precios dispersos"
    assert any(d.startswith("campo_inventado: no se pudo aplicar") for d in resultado.campos_descartados)


def test_valor_invalido_se_descarta_y_el_turno_sigue(orquestador, proyecto, falso):
    malo = {"mensaje": "Registrado.", "cambios": [{"campo": "requisitos_funcionales", "respaldo": "Hola", "valor": [{"sin_id": True}]}]}
    falso.agregar(malo)
    resultado = orquestador.turno("Hola")
    assert len(falso.llamadas) == 1
    assert proyecto.artefacto(Etapa.PRODUCTO).requisitos_funcionales == []
    assert resultado.campos_descartados and resultado.campos_descartados[0].startswith("requisitos_funcionales:")
    assert [m.contenido for m in proyecto.mensajes] == ["Hola", "Registrado."]


def test_json_invalido_si_se_reintenta(orquestador, proyecto, falso):
    """Lo que no se puede usar en absoluto (no es JSON, falta el mensaje) sí se pide de nuevo."""
    falso.agregar("esto no es json", {"mensaje": "ok"})
    resultado = orquestador.turno("Hola")
    assert resultado.reintentos == 1 and len(falso.llamadas) == 2


def test_lista_enviada_como_texto_json_se_decodifica(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "cambios": [{"campo": "plataformas", "respaldo": "Android e iOS", "valor": '["Android", "iOS"]'}]})
    orquestador.turno("Android e iOS")
    assert proyecto.artefacto(Etapa.PRODUCTO).plataformas == ["Android", "iOS"]


def test_no_puede_cambiar_otra_etapa(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "x", "cambios": [{"campo": "motor", "valor": "MySQL", "etapa": "datos"}]})
    resultado = orquestador.turno("Hola")
    assert resultado.reintentos == 0 and len(falso.llamadas) == 1  # T115: se descarta, no se reintenta
    assert proyecto.artefacto(Etapa.DATOS).motor is None
    assert resultado.campos_descartados == ["datos.motor: solo se modifica la etapa actual"]


def test_contradiccion_se_registra_como_bloqueante(orquestador, proyecto, falso):
    falso.agregar(
        {"mensaje": "Detecté un choque.", "contradicciones": [{"descripcion": "RN-01 dice X pero ahora Y", "sugerencia": "Elegir una", "antes": "RN-01: solo con stock", "ahora": "Mostrar también las sin stock"}]}
    )
    resultado = orquestador.turno("Cambio de opinión")
    assert resultado.contradicciones[0].bloqueante
    assert proyecto.preguntas_abiertas(solo_bloqueantes=True)


def test_preguntas_duplicadas_no_se_repiten(orquestador, proyecto, falso):
    pregunta = {"texto": "¿Web o móvil?", "bloqueante": True}
    falso.agregar({"mensaje": "a", "preguntas_nuevas": [pregunta]}, {"mensaje": "b", "preguntas_nuevas": [pregunta]})
    orquestador.turno("1")
    orquestador.turno("2")
    assert len(proyecto.preguntas) == 1


def test_aprobar_bloqueado_solo_por_bloqueantes(orquestador, proyecto):
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Web?", bloqueante=True)
    problemas = orquestador.aprobar()
    assert any("bloqueante" in p for p in problemas)
    # el checklist incompleto no aparece como impedimento: es un pendiente
    assert not any("nombre del producto" in p for p in problemas)
    assert proyecto.estado(Etapa.PRODUCTO) == EstadoEtapa.EN_CURSO


def test_aprobar_con_pendientes_los_registra(orquestador, proyecto):
    proyecto.guardar_artefacto(Etapa.PRODUCTO, {"nombre_producto": "Algo", "problema": "Uno"}, "prueba")
    faltan = orquestador.pendientes()
    assert any("MVP" in f for f in faltan)
    assert orquestador.aprobar() == []
    assert proyecto.estado(Etapa.PRODUCTO) == EstadoEtapa.APROBADA
    assert f"con {len(faltan)} pendientes" in proyecto.auditoria[-1].detalle
    assert orquestador.pendientes(Etapa.PRODUCTO) == faltan


def test_pregunta_no_bloqueante_no_impide_aprobar(orquestador, proyecto):
    proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Color?", bloqueante=False)
    assert orquestador.aprobar() == []


def test_maximo_una_bloqueante_por_turno_y_con_motivo(orquestador, proyecto, falso):
    falso.agregar(
        {
            "mensaje": "Tengo dudas.",
            "preguntas_nuevas": [
                {"texto": "¿Sin motivo?", "bloqueante": True},
                {"texto": "¿Los usuarios necesitan cuenta?", "bloqueante": True, "motivo": "Cambia datos y API."},
                {"texto": "¿Pueden pagar en la app?", "bloqueante": True, "motivo": "Cambia todo."},
            ],
        }
    )
    resultado = orquestador.turno("Quiero una app")
    # Desde T72 la bloqueante válida va primera en la fila, porque es la que se muestra.
    assert [(p.texto, p.bloqueante) for p in resultado.preguntas_nuevas] == [
        ("¿Los usuarios necesitan cuenta?", True),
        ("¿Pueden pagar en la app?", False),
        ("¿Sin motivo?", False),
    ]
    assert sum(a.accion == "pregunta_rebajada" for a in proyecto.auditoria) == 2


def test_sugerencia_se_guarda_en_la_pregunta(orquestador, proyecto, falso):
    falso.agregar(
        {
            "mensaje": "Una duda.",
            "preguntas_nuevas": [
                {"texto": "¿Cuántos resultados por página?", "bloqueante": False, "sugerencia": "Lo habitual es 20."}
            ],
        }
    )
    resultado = orquestador.turno("Hola")
    assert resultado.preguntas_nuevas[0].sugerencia == "Lo habitual es 20."


def test_responder_cierra_la_pregunta_aunque_la_ia_lo_olvide(orquestador, proyecto, falso):
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Web o Android?", bloqueante=True)
    falso.agregar({"mensaje": "Anotado.", "cambios": [{"campo": "plataformas", "valor": ["Android"]}]})
    resultado = orquestador.responder(pregunta.id, "Android")
    assert pregunta.estado == EstadoPregunta.RESPONDIDA
    assert "Android" in pregunta.respuesta
    assert [p.id for p in resultado.preguntas_resueltas] == [pregunta.id]


def test_aprobar_avanza_a_la_siguiente_etapa(orquestador, proyecto):
    from conftest import PRODUCTO

    proyecto.guardar_artefacto(Etapa.PRODUCTO, PRODUCTO, "prueba")
    assert orquestador.aprobar() == []
    assert proyecto.estado(Etapa.PRODUCTO) == EstadoEtapa.APROBADA
    assert proyecto.etapa_actual == Etapa.DATOS
    assert proyecto.estado(Etapa.DATOS) == EstadoEtapa.EN_CURSO
    assert len(proyecto.etapas[Etapa.PRODUCTO].versiones_aprobadas) == 1


def test_etapa_aprobada_no_se_edita(orquestador, proyecto):
    from conftest import PRODUCTO

    proyecto.guardar_artefacto(Etapa.PRODUCTO, PRODUCTO, "prueba")
    orquestador.aprobar()
    proyecto.etapa_actual = Etapa.PRODUCTO
    with pytest.raises(ErrorIdeator):
        orquestador.turno("cambio")


def test_reabrir_desactualiza_las_posteriores(orquestador, proyecto):
    completar_hasta(proyecto, Etapa.API)
    afectadas = orquestador.reabrir(Etapa.DATOS)
    assert afectadas == [Etapa.API, Etapa.FRONTEND]
    assert proyecto.estado(Etapa.DATOS) == EstadoEtapa.EN_CURSO
    assert proyecto.estado(Etapa.API) == EstadoEtapa.DESACTUALIZADA
    assert proyecto.etapa_actual == Etapa.DATOS
    # al reaprobar Datos, API vuelve a quedar editable pero no aprobada
    assert orquestador.aprobar() == []
    assert proyecto.etapa_actual == Etapa.API
    assert proyecto.estado(Etapa.API) == EstadoEtapa.DESACTUALIZADA
    assert orquestador.aprobar() == []
    assert proyecto.estado(Etapa.API) == EstadoEtapa.APROBADA


def test_proponer_reemplaza_el_artefacto(orquestador, proyecto, falso):
    from conftest import DATOS

    completar_hasta(proyecto, Etapa.PRODUCTO)
    falso.agregar({"mensaje": "Propuesta lista.", "artefacto": DATOS, "supuestos_nuevos": ["IDs BIGINT"]})
    resultado = orquestador.proponer()
    assert proyecto.artefacto(Etapa.DATOS).motor == "PostgreSQL 16"
    assert resultado.supuestos_nuevos[0].texto == "IDs BIGINT"
    assert falso.llamadas[0]["nombre_esquema"] == "propuesta_datos"


def test_proponer_no_disponible_en_producto(orquestador):
    with pytest.raises(ErrorIdeator):
        orquestador.proponer()


def test_revision_puede_completar_otras_etapas(orquestador, proyecto, falso):
    completar_hasta(proyecto, Etapa.ARQUITECTURA)
    falso.agregar(
        {
            "mensaje": "Registré el tiempo de espera del GPS.",
            "cambios": [
                {
                    "etapa": "producto",
                    "campo": "casos_borde",
                    "respaldo": "El GPS espera 10 segundos",
                    "valor": [
                        {"situacion": "Sin conexión", "comportamiento": "Mensaje y reintentar"},
                        {"situacion": "GPS no responde en 10 s", "comportamiento": "Ofrecer elegir comuna"},
                    ],
                },
                {"etapa": "revision", "campo": "decisiones_finales", "valor": [{"tema": "Semillas", "decision": "52 comunas"}]},
            ],
        }
    )
    orquestador.turno("El GPS espera 10 segundos")
    assert len(proyecto.artefacto(Etapa.PRODUCTO).casos_borde) == 2
    assert proyecto.artefacto(Etapa.REVISION).decisiones_finales[0].tema == "Semillas"


def test_contexto_lleva_pendientes_de_la_etapa(proyecto):
    import json

    from ideator.prompts.constructor import construir_mensajes, construir_sistema

    vacio = json.loads(construir_mensajes(proyecto, Etapa.PRODUCTO, "hola")[-1]["content"].split("\n")[1])
    assert "pendientes" not in vacio  # etapa sin trabajar: no se listan
    proyecto.guardar_artefacto(Etapa.PRODUCTO, {"nombre_producto": "Algo"}, "prueba")
    contexto = json.loads(construir_mensajes(proyecto, Etapa.PRODUCTO, "hola")[-1]["content"].split("\n")[1])
    assert "Falta describir el problema." in contexto["pendientes"]
    assert "bloqueantes abiertas" in construir_sistema(Etapa.PRODUCTO)


def test_no_se_reabre_una_etapa_con_una_anterior_sin_aprobar(orquestador, proyecto):
    """T54: reabrir Datos mientras Producto está reabierta dejaba el proyecto sin salida."""
    completar_hasta(proyecto, Etapa.API)
    orquestador.reabrir(Etapa.PRODUCTO)
    assert proyecto.estado(Etapa.DATOS) == EstadoEtapa.DESACTUALIZADA
    with pytest.raises(ErrorIdeator) as error:
        orquestador.reabrir(Etapa.DATOS)
    assert error.value.codigo == "ETAPA_NO_REABRIBLE"
    assert "Producto" in str(error.value)
    assert proyecto.etapa_actual == Etapa.PRODUCTO  # nada cambió


def test_un_proyecto_trabado_se_recupera_reabriendo_la_primera_etapa(orquestador, proyecto):
    """Proyectos que quedaron trabados antes de T54: Producto en curso pero la actual es Datos."""
    completar_hasta(proyecto, Etapa.API)
    proyecto.etapas[Etapa.PRODUCTO].estado = EstadoEtapa.EN_CURSO
    proyecto.etapas[Etapa.DATOS].estado = EstadoEtapa.EN_CURSO
    proyecto.etapa_actual = Etapa.DATOS
    orquestador.reabrir(Etapa.PRODUCTO)
    assert proyecto.etapa_actual == Etapa.PRODUCTO
    assert proyecto.estado(Etapa.DATOS) == EstadoEtapa.DESACTUALIZADA


def test_la_respuesta_guardada_es_solo_lo_que_escribio_el_usuario(orquestador, proyecto, falso):
    """T63: antes se guardaba «Respuesta a P-001 («…»): …» y la tarjeta repetía la pregunta."""
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Quiénes la usan?")
    falso.agregar({"mensaje": "Anotado.", "preguntas_resueltas": [pregunta.id]})
    orquestador.responder(pregunta.id, "Vecinos con cuenta")
    assert pregunta.respuesta == "Vecinos con cuenta"
    # En la conversación (lo que lee la IA) sigue el mensaje completo
    assert proyecto.mensajes[-2].contenido == "Respuesta a P-001 («¿Quiénes la usan?»): Vecinos con cuenta"
