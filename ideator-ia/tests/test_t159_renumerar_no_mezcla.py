"""T159 (ensayo Salud Familiar 4-dic, tarde): la IA renumeró los requisitos y la protección de T133 pegó los
criterios del requisito anterior al nuevo que quedó con el mismo id."""
from ideator.esquemas.respuestas import Cambio
from ideator.orquestador.conservar import mantener_lo_definido

ANTES = {"requisitos_funcionales": [
    {"id": "RF-01", "descripcion": "Historial de exámenes del perfil: ver, filtrar, abrir y descargar.",
     "criterios_aceptacion": ["Los exámenes se muestran en orden cronológico.", "Se puede filtrar por fecha y especialidad."]},
    {"id": "RF-02", "descripcion": "Cuenta y perfiles: registro, inicio y cierre de sesión, recuperación de acceso.",
     "criterios_aceptacion": ["Una persona se registra con correo y contraseña.", "Puede iniciar y cerrar sesión."]},
]}


def _turno(valor, mensaje):
    cambios, avisos = mantener_lo_definido(ANTES, [Cambio(campo="requisitos_funcionales", valor=valor)], mensaje)
    return {r["id"]: r for r in cambios[0].valor}, avisos


def test_con_el_mismo_id_pero_otro_requisito_no_se_mezclan_los_criterios():
    nuevos = [
        {"id": "RF-01", "descripcion": "Cuenta y perfiles: registro, inicio y cierre de sesión, recuperación de acceso.",
         "criterios_aceptacion": ["Una persona se registra con correo y contraseña."]},
        {"id": "RF-02", "descripcion": "Carga de exámenes: PDF, JPEG o PNG hasta 10 MB y 20 páginas.",
         "criterios_aceptacion": ["Solo se aceptan PDF, JPEG o PNG de hasta 10 MB."]},
        {"id": "RF-03", "descripcion": "Historial: orden cronológico, filtros por fecha y especialidad.",
         "criterios_aceptacion": ["Los exámenes se muestran en orden cronológico."]},
    ]
    rf, _ = _turno(nuevos, "Registra como requisitos los seis módulos de la idea")
    assert rf["RF-01"]["criterios_aceptacion"] == ["Una persona se registra con correo y contraseña."]
    assert rf["RF-02"]["criterios_aceptacion"] == ["Solo se aceptan PDF, JPEG o PNG de hasta 10 MB."]


def test_el_mismo_requisito_reescrito_sigue_conservando_sus_criterios():
    nuevos = [dict(ANTES["requisitos_funcionales"][0], descripcion="Historial: orden cronológico, filtros, abrir y descargar el original.",
                   criterios_aceptacion=["Los exámenes se muestran en orden cronológico."]),
              ANTES["requisitos_funcionales"][1]]
    rf, avisos = _turno(nuevos, "Agrega que el historial muestra la institución")
    assert "Se puede filtrar por fecha y especialidad." in rf["RF-01"]["criterios_aceptacion"]
    assert avisos
