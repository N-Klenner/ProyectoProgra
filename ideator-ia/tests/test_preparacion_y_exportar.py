import copy

import pytest

from ideator.esquemas.comunes import Etapa
from ideator.exportar import ddl_sql, docker_compose, mermaid_er, renderizar
from ideator.orquestador import ErrorIdeator
from ideator.preparacion import problemas_para_generar, vacios_estructurales

from conftest import API


def test_sin_preparar_no_se_puede_generar(orquestador, proyecto_completo, tmp_path):
    problemas = problemas_para_generar(proyecto_completo)
    assert any("/preparar" in p for p in problemas)
    with pytest.raises(ErrorIdeator):
        orquestador.generar(str(tmp_path))


def test_preparar_convierte_vacios_en_preguntas(orquestador, proyecto_completo, falso):
    falso.agregar(
        {
            "mensaje": "Encontré un vacío.",
            "vacios": [
                {
                    "etapa": "frontend",
                    "descripcion": "No se define cuánto espera el GPS.",
                    "pregunta": "¿Cuánto tiempo espera la app al GPS?",
                    "opciones": ["5 s", "10 s"],
                    "bloqueante": True,
                }
            ],
        }
    )
    resultado = orquestador.preparar()
    assert resultado.preguntas_nuevas[0].etapa == Etapa.REVISION
    assert resultado.preguntas_nuevas[0].origen == "preparacion"
    problemas = problemas_para_generar(proyecto_completo)
    assert any("GPS" in p for p in problemas)


def test_generar_cuando_todo_esta_listo(orquestador, proyecto_completo, tmp_path):
    orquestador.preparar()  # el proveedor falso no reporta vacíos
    assert problemas_para_generar(proyecto_completo) == []
    rutas = orquestador.generar(str(tmp_path))
    nombres = sorted(r.name for r in rutas)
    assert nombres == ["arquitectura.md", "especificacion-producto.md", "pruebas.md"]  # T94


def test_cambio_en_la_revision_no_invalida_la_auditoria(orquestador, proyecto_completo, falso):
    """T87: antes, cada respuesta obligaba a auditar de nuevo (y cada auditoría traía preguntas nuevas)."""
    orquestador.preparar()
    falso.agregar({"mensaje": "ok", "cambios": [{"etapa": "producto", "campo": "riesgos", "respaldo": "Agrega un riesgo", "valor": ["Nuevo riesgo"]}]})
    orquestador.turno("Agrega un riesgo: nuevo riesgo")
    assert problemas_para_generar(proyecto_completo) == []


def test_reabrir_una_etapa_exige_auditar_de_nuevo(orquestador, proyecto_completo):
    orquestador.preparar()
    orquestador.reabrir(Etapa.ARQUITECTURA)
    assert any("/preparar" in p for p in problemas_para_generar(proyecto_completo))
    assert not any("/preparar" in p for p in problemas_para_generar(proyecto_completo, forzar=True))


def test_vacio_estructural_parametro_de_ruta(proyecto_completo):
    api = copy.deepcopy(API)
    api["endpoints"][1]["parametros"] = []
    proyecto_completo.guardar_artefacto(Etapa.API, api, "prueba")
    vacios = [v.descripcion for v in vacios_estructurales(proyecto_completo) if v.requerido]
    assert any("sucursal_id" in v for v in vacios)


def test_documentos_contienen_todas_las_secciones(proyecto_completo):
    proyecto_completo.agregar_supuesto(Etapa.ARQUITECTURA, "Una sola instancia de la API")
    docs = renderizar(proyecto_completo)
    espec = docs["especificacion-producto.md"]
    arq = docs["arquitectura.md"]
    for titulo in [
        "## 0. Instrucciones para la IA implementadora",
        "## 7. Requisitos funcionales",
        "## 11. Modelo de datos",
        "## 12. API",
        "### EP-02 · GET /api/v1/sucursales/{sucursal_id}",
        "## 13. Frontend",
        "## 14. Matriz de trazabilidad",
    ]:
        assert titulo in espec
    assert "| RF-02 | CU-01 | EP-02 | PANT-02 | stock_sucursal, sucursal |" in espec
    assert "App móvil con API y procesos programados" in arq
    assert "Una sola instancia de la API" in arq
    assert "{{" not in espec and "{{" not in arq
    # toda tabla debe ir precedida por una línea en blanco para que Markdown la renderice
    for doc in (espec, arq):
        lineas = doc.splitlines()
        for i, linea in enumerate(lineas[1:], start=1):
            if linea.startswith("| ") and not lineas[i - 1].startswith("|"):
                assert lineas[i - 1] == "", f"Tabla pegada al texto anterior: {lineas[i - 1]!r}"


def test_ddl_respeta_dependencias_y_claves(proyecto_completo):
    ddl = ddl_sql(proyecto_completo.artefacto(Etapa.DATOS))
    assert ddl.index("CREATE TABLE cadena") < ddl.index("CREATE TABLE sucursal")
    assert "cadena_id SMALLINT NOT NULL REFERENCES cadena(id)" in ddl
    assert "PRIMARY KEY (sucursal_id, sku)" in ddl
    assert "CHECK (cantidad >= 0)" in ddl
    assert "CREATE INDEX idx_sucursal_latitud ON sucursal (latitud);" in ddl


def test_mermaid_y_compose(proyecto_completo):
    er = mermaid_er(proyecto_completo.artefacto(Etapa.DATOS))
    assert "cadena ||--o{ sucursal" in er
    assert "DECIMAL_9_6 latitud" in er
    compose = docker_compose(proyecto_completo.artefacto(Etapa.ARQUITECTURA))
    assert "build: { context: backend, dockerfile: Dockerfile.api }" in compose
    assert "db-data: {}" in compose


def test_pendientes_de_una_etapa_impiden_generar(orquestador, proyecto_completo):
    orquestador.preparar()
    producto = dict(proyecto_completo.etapas[Etapa.PRODUCTO].artefacto, mvp_excluye=[])
    proyecto_completo.etapas[Etapa.PRODUCTO].artefacto = producto  # aprobada con un pendiente
    problemas = problemas_para_generar(proyecto_completo, forzar=True)
    assert problemas == ["Pendiente de Producto: Falta lo que queda fuera del MVP."]
    with pytest.raises(ErrorIdeator):
        orquestador.generar("no-se-usa", forzar=True)


def test_aceptados_filtran_solo_pendientes(proyecto_completo):
    producto = dict(proyecto_completo.etapas[Etapa.PRODUCTO].artefacto, mvp_excluye=[])
    proyecto_completo.etapas[Etapa.PRODUCTO].artefacto = producto
    pregunta = proyecto_completo.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Web?", bloqueante=True)
    aceptados = ["Falta lo que queda fuera del MVP.", f"Pregunta bloqueante abierta {pregunta.id}: ¿Web?"]
    problemas = problemas_para_generar(proyecto_completo, forzar=True, aceptados=aceptados)
    assert problemas == [f"Pregunta bloqueante abierta {pregunta.id}: ¿Web?"]


def test_preparacion_guarda_la_sugerencia(orquestador, proyecto_completo, falso):
    falso.agregar(
        {
            "mensaje": "Un vacío técnico.",
            "vacios": [
                {
                    "etapa": "api",
                    "descripcion": "No se define el tamaño de página.",
                    "pregunta": "¿Cuántos resultados por página?",
                    "sugerencia": "Lo habitual es 20, para respuestas livianas.",
                }
            ],
        }
    )
    resultado = orquestador.preparar()
    assert resultado.preguntas_nuevas[0].sugerencia.startswith("Lo habitual")
    assert resultado.preguntas_nuevas[0].bloqueante is False
