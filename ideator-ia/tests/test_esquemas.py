import json

from ideator.esquemas import ARTEFACTOS, Proyecto, RespuestaTurno, crear_modelo_propuesta
from ideator.esquemas.comunes import EstadoEtapa, Etapa
from ideator.prompts.constructor import construir_mensajes, construir_sistema, descripcion_campos
from ideator.proveedores import esquema_para_llm


def test_artefactos_vacios_son_validos():
    for modelo in ARTEFACTOS.values():
        modelo()  # todos los campos tienen valor por defecto


def test_esquema_para_llm_no_tiene_referencias():
    for modelo in [RespuestaTurno, crear_modelo_propuesta(ARTEFACTOS[Etapa.API])]:
        texto = json.dumps(esquema_para_llm(modelo))
        assert "$ref" not in texto
        assert "$defs" not in texto


def test_proyecto_nuevo_inicia_en_producto():
    p = Proyecto.nuevo("Mi idea", "Una app")
    assert p.etapa_actual == Etapa.PRODUCTO
    assert p.estado(Etapa.PRODUCTO) == EstadoEtapa.EN_CURSO
    assert p.estado(Etapa.DATOS) == EstadoEtapa.BLOQUEADA


def test_proyecto_se_serializa_y_recupera():
    p = Proyecto.nuevo("Mi idea", "Una app")
    p.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Web o móvil?", bloqueante=True)
    copia = Proyecto.model_validate_json(p.model_dump_json())
    assert copia.preguntas[0].id == "P-001"
    assert copia.etapas[Etapa.DATOS].estado == EstadoEtapa.BLOQUEADA


def test_descripcion_campos_lista_todos_los_campos():
    campos = descripcion_campos(ARTEFACTOS[Etapa.PRODUCTO])
    assert "requisitos_funcionales" in campos
    assert "RequisitoFuncional" in campos["requisitos_funcionales"]


def test_mensajes_terminan_con_el_usuario_y_traen_contexto():
    p = Proyecto.nuevo("Mi idea", "Una app de recetas")
    mensajes = construir_mensajes(p, Etapa.PRODUCTO, "Hola")
    assert mensajes[-1]["role"] == "user"
    assert "Una app de recetas" in mensajes[-1]["content"]
    assert "Producto" in construir_sistema(Etapa.PRODUCTO)
