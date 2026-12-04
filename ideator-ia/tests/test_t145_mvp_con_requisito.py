"""T145: cada ítem del MVP debe tener su requisito funcional.

Caso Salud Familiar (3-dic): el MVP decía «RF01 Cuenta y perfiles: …» y el RF-01 de ThinkIT era otro
(medicamentos); cuentas, perfiles e invitaciones quedaron sin requisito y ThinkIT mostraba 0 pendientes.
Los ejemplos son de rubros distintos a propósito.
"""

from __future__ import annotations

from ideator.esquemas.artefactos import ArtefactoProducto
from ideator.orquestador.consistencia import _mvp_sin_requisito


def _producto(mvp, requisitos):
    return ArtefactoProducto.model_validate({
        "mvp_incluye": mvp,
        "requisitos_funcionales": [
            {"id": f"RF-{i:02d}", "descripcion": d, "criterios_aceptacion": ["x"]} for i, d in enumerate(requisitos, 1)
        ],
    })


def test_codigo_propio_del_mvp_con_otro_requisito_es_error():
    p = _producto(
        ["RF01 Cuenta y perfiles: registro e invitaciones.", "RF02 Recetas y medicamentos: lectura de recetas."],
        ["Gestionar recetas y medicamentos del perfil.", "Ver el historial de tomas."],
    )
    problemas = _mvp_sin_requisito(p)
    assert len(problemas) == 1
    severidad, texto = problemas[0]
    assert severidad == "error"
    assert "RF-01 es «Gestionar recetas y medicamentos del perfil.»" in texto and "«Cuenta y perfiles»" in texto


def test_item_cubierto_por_cualquier_requisito_no_se_marca():
    p = _producto(
        ["Reservas de canchas: elegir día y hora.", "Pago de la reserva con tarjeta"],
        ["Pagar la reserva con tarjeta de crédito.", "El socio crea reservas de canchas por día y hora."],
    )
    assert _mvp_sin_requisito(p) == []


def test_item_sin_requisito_es_advertencia():
    p = _producto(
        ["Préstamos de libros: pedir y devolver.", "Simulación: multas por atraso ficticias."],
        ["Pedir y devolver préstamos de libros."],
    )
    assert _mvp_sin_requisito(p) == [(
        "advertencia",
        "El MVP incluye «Simulación: multas por atraso ficticias.», pero ningún requisito funcional lo cubre. "
        "Agrégalo como requisito o quítalo del MVP.",
    )]


def test_sin_requisitos_todavia_no_se_revisa():
    assert _mvp_sin_requisito(_producto(["Agenda de turnos"], [])) == []


def test_accion_que_necesita_al_servidor_sin_endpoint_es_error():
    from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoFrontend
    from ideator.orquestador.consistencia import _frontend

    f = ArtefactoFrontend.model_validate({"pantallas": [{"id": "PANT-01", "nombre": "Recibo", "acciones": [
        {"etiqueta": "Descargar PDF"}, {"etiqueta": "Cancelar"}, {"etiqueta": "Volver", "navega_a": "PANT-01"},
        {"etiqueta": "Guardar", "endpoint": "EP-01"},
    ]}]})
    a = ArtefactoApi.model_validate({"endpoints": [{"id": "EP-01", "metodo": "POST", "ruta": "/recibos", "descripcion": "x"}]})
    errores = [p.descripcion for p in _frontend(f, a) if p.severidad == "error"]
    assert errores == [
        "La acción «Descargar PDF» de PANT-01 no llama a ningún endpoint: la API no tiene cómo hacerla. "
        "Agrega el endpoint en la API (reábrela) o asocia la acción a uno que ya exista."
    ]
