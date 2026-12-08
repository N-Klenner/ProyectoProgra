"""T181: lo que deja dos respuestas para lo mismo es un pendiente y no deja generar los documentos.

Casos tomados de la evaluación del caso Salud Familiar (7-dic): «queda pendiente de confirmar», «menos de 5 días»
frente a «5 días o menos», «perfil ajeno responde 403» con los endpoints en 404 y `comuna` sin columna.
"""

from __future__ import annotations

from conftest import completar_hasta
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import vigencia
from ideator.orquestador.compuertas import no_se_aceptan_a_mano, pendientes
from ideator.preparacion import problemas_para_generar


def en_revision() -> Proyecto:
    return completar_hasta(Proyecto.nuevo("Salud", "Salud familiar."), Etapa.ARQUITECTURA)


def textos(p: Proyecto) -> list[str]:
    return [h.texto for h in vigencia.hallazgos(p)]


def test_el_proyecto_base_no_tiene_inconsistencias():
    assert textos(en_revision()) == []


# --- 1. Decisiones abiertas ------------------------------------------------------------------------------------


def test_pendiente_de_confirmar_en_un_supuesto():
    p = en_revision()
    s = p.agregar_supuesto(Etapa.ARQUITECTURA, "La identidad del operador de RF-07 queda pendiente de confirmar.")
    hallado = textos(p)
    assert any(s.id in t and "pendiente de confirmar" in t for t in hallado)


def test_a_verificar_y_reabrir_datos_en_el_cuerpo():
    p = en_revision()
    p.etapas[Etapa.ARQUITECTURA].artefacto["observabilidad"] = "Logs en stdout. Expo SDK 52 a verificar."
    p.etapas[Etapa.PRODUCTO].artefacto["seguridad"].append("El retiro de consentimiento obliga a reabrir Datos.")
    hallado = textos(p)
    assert any("a verificar" in t for t in hallado)
    assert any("reabrir datos" in t for t in hallado)


def test_el_estado_de_una_toma_no_es_una_decision_abierta():
    p = en_revision()
    p.agregar_supuesto(Etapa.API, "Las tomas por confirmar aparecen arriba; el cuidador vuelve a confirmar si falla.")
    assert textos(p) == []


# --- 2. Umbrales ---------------------------------------------------------------------------------------------


def test_menos_de_5_dias_y_5_dias_o_menos_chocan():
    p = en_revision()
    p.etapas[Etapa.PRODUCTO].artefacto["reglas_negocio"].append(
        {"id": "RN-02", "descripcion": "El aviso de reposición sale cuando la cobertura es de 5 días o menos."}
    )
    p.agregar_supuesto(Etapa.PRUEBAS, "El aviso de reposición se crea cuando quedan menos de 5 días de cobertura.")
    hallado = [h for h in vigencia.hallazgos(p) if "5 días" in h.texto]
    assert len(hallado) == 1
    assert hallado[0].etapa == Etapa.PRUEBAS  # se corrige en la última etapa involucrada
    assert "RN-02" in hallado[0].texto and "S-001" in hallado[0].texto


def test_limites_complementarios_no_chocan():
    p = en_revision()
    p.etapas[Etapa.PRODUCTO].artefacto["reglas_negocio"].append(
        {"id": "RN-02", "descripcion": "Un paciente menor de 18 años necesita tutor; con 18 años o más se registra solo."}
    )
    assert textos(p) == []


def test_el_mismo_numero_en_temas_distintos_no_choca():
    p = en_revision()
    p.agregar_supuesto(Etapa.API, "La invitación vence hasta 48 horas después de creada.")
    p.agregar_supuesto(Etapa.API, "Los respaldos con menos de 48 horas de antigüedad se conservan siempre.")
    assert textos(p) == []


# --- 3. Códigos HTTP -----------------------------------------------------------------------------------------


def _api_con_ajeno(p: Proyecto, codigo: int = 404) -> None:
    ep = p.etapas[Etapa.API].artefacto["endpoints"][1]
    ep["respuestas"].append({"codigo": codigo, "cuando": "La sucursal es de otro usuario o no le pertenece", "codigo_error": "NO_ENCONTRADO"})


def test_un_supuesto_dice_403_para_ajenos_y_la_api_404():
    p = en_revision()
    _api_con_ajeno(p)
    s = p.agregar_supuesto(Etapa.API, "Un recurso al que el usuario no pertenece responde 403.")
    hallado = textos(p)
    assert any("responde 404" in t and s.id in t for t in hallado)


def test_403_por_rol_no_es_contradiccion():
    p = en_revision()
    _api_con_ajeno(p)
    p.agregar_supuesto(
        Etapa.API,
        "Respuesta 404 cuando la persona no tiene ningún permiso sobre el perfil, y 403 cuando pertenece pero su rol no alcanza.",
    )
    assert textos(p) == []


def test_una_prueba_que_espera_403_para_un_ajeno():
    p = en_revision()
    _api_con_ajeno(p)
    caso = dict(p.etapas[Etapa.PRUEBAS].artefacto["casos"][0])
    caso.update(id="PR-50", dado="Beto pide una sucursal ajena", cuando="GET la sucursal", entonces="Responde 403")
    p.etapas[Etapa.PRUEBAS].artefacto["casos"].append(caso)
    hallado = [h for h in vigencia.hallazgos(p) if "PR-50" in h.texto]
    assert hallado and hallado[0].etapa == Etapa.PRUEBAS


def test_el_mismo_codigo_de_error_con_dos_estados():
    p = en_revision()
    eps = p.etapas[Etapa.API].artefacto["endpoints"]
    eps[0]["respuestas"].append({"codigo": 404, "cuando": "x", "codigo_error": "PERFIL_NO_ENCONTRADO"})
    eps[1]["respuestas"].append({"codigo": 403, "cuando": "y", "codigo_error": "PERFIL_NO_ENCONTRADO"})
    assert any("PERFIL_NO_ENCONTRADO" in t for t in textos(p))


# --- 4. Columnas ---------------------------------------------------------------------------------------------


def test_un_cuerpo_con_un_dato_que_la_base_no_guarda():
    p = en_revision()
    ep = p.etapas[Etapa.API].artefacto["endpoints"][1]
    ep.update(metodo="POST", cuerpo_ejemplo='{"nombre": "Centro", "comuna": "Ñuñoa", "version": 2, "password": "x"}')
    hallado = textos(p)
    assert any("«comuna»" in t for t in hallado)
    assert not any("«version»" in t or "«password»" in t for t in hallado)


# --- Efecto: pendiente, bloquea generar y el owner lo puede marcar ---------------------------------------------


def test_es_pendiente_de_su_etapa_bloquea_generar_y_se_puede_marcar():
    p = en_revision()
    p.agregar_supuesto(Etapa.API, "El operador interno queda por definir.")
    texto = next(t for t in pendientes(p, Etapa.API) if t.startswith(vigencia.PREFIJO))
    assert texto not in no_se_aceptan_a_mano(p, Etapa.API)
    assert any(texto in problema for problema in problemas_para_generar(p, forzar=True))
    assert not any(texto in problema for problema in problemas_para_generar(p, forzar=True, aceptados={texto}))


def test_retirar_el_supuesto_lo_resuelve():
    p = en_revision()
    s = p.agregar_supuesto(Etapa.API, "El operador interno queda por definir.")
    assert pendientes(p, Etapa.API)
    p.retirar_supuesto(s.id)
    assert not [t for t in pendientes(p, Etapa.API) if t.startswith(vigencia.PREFIJO)]


def test_lo_que_solo_esta_en_la_revision_se_muestra_en_arquitectura():
    p = en_revision()
    p.agregar_supuesto(Etapa.REVISION, "La versión del SDK está por definir.")
    assert any(t.startswith(vigencia.PREFIJO) for t in pendientes(p, Etapa.ARQUITECTURA))
    assert pendientes(p, Etapa.REVISION) == []
