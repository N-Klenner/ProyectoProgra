"""T127: fallas del programa que aparecieron en tres corridas de 0 a 100 en rubros distintos (21-11).

1. Taller mecánico: el chequeo «sin cuentas» (T117) tomaba «Cliente: pide hora sin cuenta» como si nadie del
   producto tuviera cuenta, y exigía quitar el ingreso del dueño y los mecánicos, que sí lo pidieron.
2. Taller mecánico: «10:00 + 1 h = 11:00; 11:00 ≥ 11:00» se leía «00 ≥ 11» y la prueba se rechazaba como falsa.
3. Taller mecánico: «POST /horas/{id}/aviso-listo» (una acción, sin cuerpo) salía como pregunta bloqueante con
   jerga para el usuario: «EP-05 (POST) no documenta el cuerpo de la solicitud».
"""

from __future__ import annotations

import pytest

from ideator.esquemas.artefactos import ArtefactoProducto, ArtefactoApi
from ideator.esquemas.comunes import Etapa
from ideator.orquestador import coherencia
from ideator.preparacion.preparacion import vacios_estructurales


def _producto(usuarios, **extra):
    return ArtefactoProducto.model_validate({"usuarios": usuarios, **extra})


def test_sin_cuenta_de_un_tipo_de_usuario_no_quita_las_cuentas_de_los_demas():
    p = _producto([
        {"id": "U-01", "nombre": "Cliente", "descripcion": "Pide hora sin cuenta."},
        {"id": "U-02", "nombre": "Dueño", "descripcion": "Administra la agenda."},
    ], seguridad=["Los clientes no crean cuenta; solo dejan nombre y teléfono."])
    assert coherencia.frase_sin_cuentas(p) is None


def test_sin_cuenta_de_todos_los_tipos_si_cuenta():
    p = _producto([
        {"id": "U-01", "nombre": "Socio", "descripcion": "Usa la app sin cuenta."},
    ])
    assert coherencia.frase_sin_cuentas(p)


def test_una_frase_general_sin_cuentas_sigue_valiendo():
    p = _producto(
        [{"id": "U-01", "nombre": "Persona", "descripcion": "Busca."}, {"id": "U-02", "nombre": "Admin", "descripcion": "Carga."}],
        mvp_excluye=["Sin login en la primera versión"],
    )
    assert coherencia.frase_sin_cuentas(p) == "Sin login en la primera versión"


@pytest.mark.parametrize("calculo, falso", [
    ("10:00 + 1 h = 11:00; 11:00 ≥ 11:00 → no se traslapa", False),
    ("12:00 + 1 h = 13:00 ≤ 13:00 → se ofrece; 13:00 + 1 h = 14:00 > 13:00 → no", False),
    ("08:30 + 90 min = 10:00", False),
    ("10:00 + 1 h = 12:00", True),
    ("11:00 < 10:30", True),
])
def test_cuentas_con_horas_de_reloj(calculo, falso):
    assert bool(coherencia.calculo_falso(calculo)) is falso


def _api(ruta, metodo="POST", **extra):
    return ArtefactoApi.model_validate({"convenciones": {}, "endpoints": [{
        "id": "EP-09", "metodo": metodo, "ruta": ruta, "descripcion": "x", "respuestas": [{"codigo": 200, "cuando": "ok"}],
        **extra,
    }]})


@pytest.mark.parametrize("ruta, metodo, exige", [
    ("/horas/{id}/aviso-listo", "POST", False),   # acción sobre un recurso que existe
    ("/turnos/{id}/inscripcion", "POST", False),
    ("/horas", "POST", True),                       # crea algo: tiene que decir con qué datos
    ("/horas/{id}", "PATCH", True),                 # modifica: tiene que decir qué cambia
])
def test_cuerpo_de_solicitud_solo_donde_hace_falta(proyecto, ruta, metodo, exige):
    proyecto.etapas[Etapa.API].artefacto = _api(ruta, metodo, parametros=[
        {"nombre": "id", "ubicacion": "ruta", "tipo": "integer"}] if "{id}" in ruta else []).model_dump()
    textos = [v.descripcion for v in vacios_estructurales(proyecto)]
    assert any("no documenta el cuerpo" in t for t in textos) is exige
