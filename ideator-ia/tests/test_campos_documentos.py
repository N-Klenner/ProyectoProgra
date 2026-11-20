"""T56: los datos que necesitan los documentos se ven como pendientes en cada etapa, no recién en la Revisión."""

from ideator.esquemas.comunes import Etapa
from ideator.orquestador.compuertas import CAMPOS_DOCUMENTOS, checklist, pendientes
from ideator.preparacion import problemas_para_generar


def test_los_campos_de_los_documentos_son_pendientes_de_su_etapa(proyecto):
    faltan = pendientes(proyecto, Etapa.PRODUCTO)
    for texto in CAMPOS_DOCUMENTOS[Etapa.PRODUCTO].values():
        assert texto in faltan
    assert "Falta la ruta base de la API en las convenciones (por ejemplo, /api)." in checklist(proyecto, Etapa.API)


def test_con_todo_completo_no_quedan_pendientes(proyecto_completo):
    for etapa in CAMPOS_DOCUMENTOS:
        assert pendientes(proyecto_completo, etapa) == []


def test_un_campo_vacio_aparece_una_sola_vez_al_generar(proyecto_completo):
    artefacto = dict(proyecto_completo.etapas[Etapa.PRODUCTO].artefacto, resumen=None)
    proyecto_completo.guardar_artefacto(Etapa.PRODUCTO, artefacto, "prueba")
    problemas = problemas_para_generar(proyecto_completo, forzar=True)
    assert problemas == ["Pendiente de Producto: Falta el resumen del producto (qué es, en 2 a 4 frases)."]


def test_marcarlo_a_mano_no_permite_generar_sin_el_dato(proyecto_completo):
    artefacto = dict(proyecto_completo.etapas[Etapa.FRONTEND].artefacto, plataforma="")
    proyecto_completo.guardar_artefacto(Etapa.FRONTEND, artefacto, "prueba")
    texto = CAMPOS_DOCUMENTOS[Etapa.FRONTEND]["plataforma"]
    assert problemas_para_generar(proyecto_completo, forzar=True, aceptados={texto}) == [f"Pendiente de Frontend: {texto}"]
