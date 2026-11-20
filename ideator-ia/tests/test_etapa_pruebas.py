"""T94: etapa Pruebas entre Frontend y Arquitectura, con origen verificado de cada prueba.

Una prueba solo se guarda si su origen (RF, RN, CB, DEF, EP, P o «usuario») existe y su cita está de verdad
en ese elemento. La cobertura exige pruebas para cada criterio y un caso borde o de error por requisito.
"""

import copy
import json

from conftest import PRUEBAS, completar_hasta

from ideator.esquemas.comunes import ORDEN_ETAPAS, EstadoEtapa, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.exportar import renderizar
from ideator.orquestador import Orquestador
from ideator.orquestador.compuertas import pendientes
from ideator.orquestador.origen import cobertura, faltas_de_cobertura, fuentes, motivo_rechazo, resumen_origen
from ideator.orquestador.respaldo import normalizar
from ideator.esquemas.artefactos import CasoPrueba
from ideator.prompts.constructor import contexto_proyecto
from ideator.proveedores import ProveedorFalso


def _caso(**cambios) -> dict:
    base = {
        "id": "PR-09", "nombre": "x", "tipo": "unitaria", "clase": "normal", "origen": "RF-01",
        "cita": "Sugerencias desde 3 caracteres", "dado": "d", "cuando": "c", "entonces": "e",
    }
    return {**base, **cambios}


def _en_pruebas() -> Proyecto:
    return completar_hasta(Proyecto.nuevo("Farmacias", "Comparar farmacias"), Etapa.FRONTEND)


def test_siete_etapas_con_pruebas_entre_frontend_y_arquitectura():
    assert ORDEN_ETAPAS.index(Etapa.PRUEBAS) == ORDEN_ETAPAS.index(Etapa.FRONTEND) + 1
    assert ORDEN_ETAPAS.index(Etapa.ARQUITECTURA) == ORDEN_ETAPAS.index(Etapa.PRUEBAS) + 1
    proyecto = Proyecto.nuevo("A", "B")
    assert len(proyecto.etapas) == 7 and proyecto.estado(Etapa.PRUEBAS) == EstadoEtapa.BLOQUEADA


def test_aprobar_frontend_lleva_a_pruebas():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.API)
    Orquestador(proyecto, ProveedorFalso()).aprobar()
    assert proyecto.etapa_actual == Etapa.PRUEBAS and proyecto.estado(Etapa.PRUEBAS) == EstadoEtapa.EN_CURSO


def _guardado_antes_de_t94(actual: str, estados: dict[str, str]) -> dict:
    datos = json.loads(Proyecto.nuevo("Viejo", "x").model_dump_json())
    del datos["etapas"]["pruebas"]
    for etapa, estado in estados.items():
        datos["etapas"][etapa]["estado"] = estado
    datos["etapa_actual"] = actual
    datos["preparacion_en_version"] = 3
    return datos


def test_proyecto_viejo_en_arquitectura_pasa_a_pruebas_y_lo_posterior_queda_por_revisar():
    aprobadas = {e: "aprobada" for e in ("producto", "datos", "api", "frontend", "arquitectura")}
    proyecto = Proyecto.model_validate(_guardado_antes_de_t94("revision", {**aprobadas, "revision": "en_curso"}))
    assert proyecto.etapa_actual == Etapa.PRUEBAS
    assert proyecto.estado(Etapa.PRUEBAS) == EstadoEtapa.EN_CURSO
    assert proyecto.estado(Etapa.ARQUITECTURA) == EstadoEtapa.DESACTUALIZADA
    assert proyecto.estado(Etapa.REVISION) == EstadoEtapa.DESACTUALIZADA
    assert proyecto.estado(Etapa.FRONTEND) == EstadoEtapa.APROBADA
    assert proyecto.preparacion_en_version is None  # la auditoría final se vuelve a hacer


def test_proyecto_viejo_antes_de_frontend_deja_pruebas_bloqueada():
    proyecto = Proyecto.model_validate(_guardado_antes_de_t94("datos", {"producto": "aprobada", "datos": "en_curso"}))
    assert proyecto.etapa_actual == Etapa.DATOS
    assert proyecto.estado(Etapa.PRUEBAS) == EstadoEtapa.BLOQUEADA
    assert proyecto.preparacion_en_version == 3


def test_motivos_de_rechazo_del_origen():
    proyecto = _en_pruebas()
    catalogo = fuentes(proyecto)
    assert {"RF-01", "RF-02", "RN-01", "CB-01", "EP-01", "EP-02"} <= set(catalogo)
    assert motivo_rechazo(CasoPrueba(**_caso()), catalogo) is None
    assert "no existe" in motivo_rechazo(CasoPrueba(**_caso(origen="RF-09")), catalogo)
    assert "no aparece en RF-01" in motivo_rechazo(CasoPrueba(**_caso(cita="El precio se redondea a la decena")), catalogo)
    assert "no trae la cita" in motivo_rechazo(CasoPrueba(**_caso(cita="")), catalogo)
    # Un supuesto no certifica una prueba: lo decidió la IA, no el equipo.
    proyecto.agregar_supuesto(Etapa.API, "Las sugerencias se ordenan alfabéticamente")
    assert "no existe" in motivo_rechazo(CasoPrueba(**_caso(origen="S-001", cita="Las sugerencias se ordenan alfabéticamente")), fuentes(proyecto))


def test_origen_usuario_se_busca_en_lo_que_escribio_el_equipo():
    caso = CasoPrueba(**_caso(origen="usuario", cita="si escribo un número de lote no debe sugerir nada"))
    textos = [normalizar("Agrega una prueba: si escribo un número de lote no debe sugerir nada")]
    assert motivo_rechazo(caso, {}, textos) is None
    assert "no escribió" in motivo_rechazo(caso, {}, [normalizar("otra cosa")])
    assert motivo_rechazo(caso, {}) is None  # edición manual: la escribió el equipo


def test_respuesta_del_usuario_certifica_una_prueba():
    proyecto = _en_pruebas()
    pregunta = proyecto.agregar_pregunta(etapa=Etapa.PRUEBAS, texto="¿Cuántos segundos es rápido?")
    pregunta.estado, pregunta.respuesta = "respondida", "Menos de 2 segundos con 100 sucursales"
    caso = CasoPrueba(**_caso(origen=pregunta.id, cita="Menos de 2 segundos"))
    assert motivo_rechazo(caso, fuentes(proyecto)) is None


def test_turno_guarda_solo_las_pruebas_con_origen_verificado():
    proyecto = _en_pruebas()
    falso = ProveedorFalso([{
        "mensaje": "Agregué pruebas.",
        "cambios": [{"campo": "casos", "valor": [
            _caso(id="PR-01"),
            _caso(id="PR-02", cita="Debe responder en menos de 1 segundo"),  # el requisito no dice eso
            _caso(id="PR-03", origen="RF-07"),  # no existe
        ]}],
    }])
    resultado = Orquestador(proyecto, falso).turno("Genera las pruebas de búsqueda")
    assert [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]] == ["PR-01"]
    assert resultado.campos_descartados == [
        "casos.PR-02: la cita no aparece en RF-01", "casos.PR-03: su origen RF-07 no existe en la especificación aprobada",
    ]
    assert len(falso.llamadas) == 1  # descartar no provoca reintento


def test_propuesta_de_pruebas_tambien_se_filtra():
    proyecto = _en_pruebas()
    artefacto = copy.deepcopy(PRUEBAS)
    artefacto["casos"].append(_caso(id="PR-08", origen="RN-01", cita="Se muestra el precio con IVA"))
    falso = ProveedorFalso([{"mensaje": "Propuesta.", "artefacto": artefacto}])
    resultado = Orquestador(proyecto, falso).proponer()
    ids = [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]]
    assert "PR-08" not in ids and len(ids) == len(PRUEBAS["casos"])
    assert resultado.campos_descartados == ["casos.PR-08: la cita no aparece en RN-01"]


def test_contexto_de_la_etapa_trae_lo_que_se_puede_citar():
    contexto = contexto_proyecto(_en_pruebas(), Etapa.PRUEBAS)
    ids = {f["id"] for f in contexto["fuentes_de_pruebas"]}
    assert {"RF-01", "CB-01", "EP-02"} <= ids
    cb = next(f for f in contexto["fuentes_de_pruebas"] if f["id"] == "CB-01")
    assert cb["citables"] == ["Sin conexión: Mensaje y reintentar"]
    assert "RF-01 no tiene pruebas." in contexto["cobertura_pendiente"]


def test_cobertura_completa_sin_pendientes():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.PRUEBAS)
    assert pendientes(proyecto, Etapa.PRUEBAS) == []
    rf01 = next(c for c in cobertura(proyecto) if c.id == "RF-01")
    assert rf01.pruebas == ["PR-01", "PR-02"] and rf01.con_borde
    assert rf01.criterios == [("Sugerencias desde 3 caracteres", ["PR-01", "PR-02"])]


def test_solo_el_ejemplo_feliz_es_pendiente():
    """Sobreajuste: un requisito probado solo con el caso normal deja pasar una implementación que solo
    cumple el ejemplo. Falta también el caso borde de Producto y la regla RN-01."""
    proyecto = _en_pruebas()
    proyecto.etapas[Etapa.PRUEBAS].artefacto = {"enfoque": "x", "casos": [_caso(id="PR-01")], "datos_prueba": []}
    faltas = faltas_de_cobertura(proyecto)
    assert "RF-01 solo tiene pruebas del caso normal: falta un caso borde o de error." in faltas
    assert "RF-02 no tiene pruebas." in faltas
    assert "RN-01 (Solo sucursales con stock) no tiene pruebas." in faltas
    assert "CB-01 (Sin conexión) no tiene pruebas." in faltas


def test_criterio_sin_prueba_es_pendiente():
    proyecto = _en_pruebas()
    proyecto.etapas[Etapa.PRODUCTO].artefacto["requisitos_funcionales"][0]["criterios_aceptacion"].append("Máximo 10 sugerencias")
    proyecto.etapas[Etapa.PRUEBAS].artefacto = copy.deepcopy(PRUEBAS)
    assert "RF-01: el criterio «Máximo 10 sugerencias» no tiene prueba." in pendientes(proyecto, Etapa.PRUEBAS)


def test_edicion_manual_con_cita_falsa_queda_pendiente_y_fuera_del_documento():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.ARQUITECTURA)
    artefacto = proyecto.etapas[Etapa.PRUEBAS].artefacto
    artefacto["casos"].append(_caso(id="PR-08", cita="Ordena por precio"))
    assert any(p.startswith("PR-08: la cita no aparece en RF-01") for p in pendientes(proyecto, Etapa.PRUEBAS))
    assert resumen_origen(proyecto)["PR-08"]["verificado"] is False
    documento = renderizar(proyecto)["pruebas.md"]
    assert "### PR-08" not in documento and "Quedaron fuera 1 pruebas sin origen verificable: PR-08" in documento


def test_datos_de_prueba_se_revisan_contra_el_modelo():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.PRUEBAS)
    artefacto = proyecto.etapas[Etapa.PRUEBAS].artefacto
    artefacto["datos_prueba"] += [
        {"nombre": "fantasma", "entidad": "farmacia", "registros": "[]"},
        {"nombre": "roto", "entidad": "cadena", "registros": "[{id: 1"},
        {"nombre": "extra", "entidad": "cadena", "registros": '[{"id": 3, "color": "rojo"}]'},
    ]
    faltas = pendientes(proyecto, Etapa.PRUEBAS)
    assert "Los datos «fantasma» usan la entidad 'farmacia', que no está en el modelo de datos." in faltas
    assert "Los datos «roto» no son un JSON válido." in faltas
    from ideator.orquestador.consistencia import verificar_etapa

    advertencias = [p.descripcion for p in verificar_etapa(proyecto, Etapa.PRUEBAS) if p.severidad == "advertencia"]
    assert "Los datos «extra» usan columnas que 'cadena' no tiene: color." in advertencias


def test_mismos_datos_para_el_mismo_origen_es_advertencia():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.PRUEBAS)
    casos = proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]
    casos.append({**casos[0], "id": "PR-10"})
    from ideator.orquestador.consistencia import verificar_etapa

    textos = [p.descripcion for p in verificar_etapa(proyecto, Etapa.PRUEBAS)]
    assert "PR-01 y PR-10 prueban RF-01 con los mismos datos: cambia los datos de una." in textos


def test_documentos_traen_pruebas_y_trazabilidad():
    documentos = renderizar(completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.ARQUITECTURA))
    especificacion, pruebas, arquitectura = documentos["especificacion-producto.md"], documentos["pruebas.md"], documentos["arquitectura.md"]
    assert "| RF-01 | EP-01 | PANT-01 | cadena | PR-01, PR-02 |" in especificacion
    assert "| CB-01 | Sin conexión | Mensaje y reintentar |" in especificacion
    assert "`pruebas.md` trae las pruebas" in especificacion
    assert "**Origen:** CB-01 (caso borde, decidido por el equipo) · «Sin conexión: Mensaje y reintentar»" in pruebas
    assert '  {"id": 1, "nombre": "Cadena Norte"},' in pruebas
    assert "## 11. Automatización de las pruebas" in arquitectura and "(7 casos, cada uno con su origen)" in arquitectura


def test_pruebas_que_la_ia_no_reenvia_se_mantienen():
    """Un modelo chico suele mandar solo la prueba nueva: reemplazar la lista borraría las anteriores."""
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    proyecto.etapas[Etapa.PRUEBAS].artefacto = copy.deepcopy(PRUEBAS)
    nueva = _caso(id="PR-08", clase="borde", dado="Se escriben 3 espacios", cuando="Se busca", entonces="Sin sugerencias")
    corregida = {**PRUEBAS["casos"][0], "entonces": "Aparece 'Paracetamol 500 mg' primero"}
    falso = ProveedorFalso([{"mensaje": "Listo.", "cambios": [{"campo": "casos", "valor": [corregida, nueva]}]}])
    Orquestador(proyecto, falso).turno("Agrega una prueba con espacios")
    casos = proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert [c["id"] for c in casos] == [c["id"] for c in PRUEBAS["casos"]] + ["PR-08"]
    assert casos[0]["entonces"] == "Aparece 'Paracetamol 500 mg' primero"


def test_si_el_usuario_pide_quitar_la_lista_de_la_ia_es_la_completa():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    proyecto.etapas[Etapa.PRUEBAS].artefacto = copy.deepcopy(PRUEBAS)
    sin_la_7 = PRUEBAS["casos"][:6]
    falso = ProveedorFalso([{"mensaje": "Quité PR-07.", "cambios": [{"campo": "casos", "valor": sin_la_7}]}])
    Orquestador(proyecto, falso).turno("Quita la PR-07, está repetida")
    assert [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]] == [c["id"] for c in sin_la_7]


def test_la_propuesta_no_borra_las_pruebas_que_pidio_el_equipo():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    pedida = _caso(id="PR-20", origen="usuario", cita="probar con tildes")
    proyecto.etapas[Etapa.PRUEBAS].artefacto = {"enfoque": "x", "casos": [pedida], "datos_prueba": []}
    falso = ProveedorFalso([{"mensaje": "Propuesta.", "artefacto": copy.deepcopy(PRUEBAS)}])
    Orquestador(proyecto, falso).proponer()
    assert [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]][-1] == "PR-20"
