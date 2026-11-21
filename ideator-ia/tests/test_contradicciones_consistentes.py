"""T110: una contradicción que la IA misma describe como consistente no se le pregunta al usuario.

Reproduce P-004 de la prueba de Nico (21-11, Qwen 3.5 9B, Producto): una «Contradicción bloqueante» cuyo
texto decía que todo era consistente y cuyo «antes» era «No hay contradicción detectada…». Las
contradicciones reales (dos afirmaciones del usuario que no pueden ser ciertas a la vez) se siguen
preguntando.
"""

import pytest

from ideator.esquemas.respuestas import ContradiccionDetectada
from ideator.orquestador.cobertura import es_de_respaldo
from ideator.orquestador.contradicciones import motivo_descarte

# Tal cual la captura de Nico.
P004_CONSISTENTE = {
    "descripcion": (
        "El usuario confirma que los datos se obtienen automáticamente ('saque esa información solo'), lo cual "
        "es consistente con la idea inicial de no ingresar datos a mano y con la decisión de no tener cuentas "
        "ni administradores."
    ),
    "antes": (
        "No hay contradicción detectada. La respuesta del usuario refuerza el enfoque sin login y sin entrada "
        "manual."
    ),
    "ahora": "Confirmación de extracción automática desde Salcobrand y Cruz Verde.",
    "severidad": "error",
}

REALES = [
    {
        "descripcion": "Antes dijo que no habría cuentas y ahora pide que cada usuario inicie sesión.",
        "antes": "No quiero cuentas ni administradores",
        "ahora": "Que cada usuario entre con su correo y contraseña",
        "severidad": "error",
    },
    {
        "descripcion": "Los datos iban a obtenerse solos y ahora el usuario quiere cargarlos a mano.",
        "antes": "Que saque esa información solo",
        "ahora": "Yo voy a subir los precios a mano cada mañana",
        "severidad": "error",
    },
    {
        "descripcion": "Lo nuevo no es compatible con lo anterior: se pidió solo Santiago y ahora todo Chile.",
        "antes": "Solo farmacias de Santiago",
        "ahora": "Todas las farmacias de Chile",
        "severidad": "error",
    },
    {
        "descripcion": "Esto es incompatible con lo decidido: no se iba a guardar la ubicación.",
        "antes": "No guardar la ubicación de nadie",
        "ahora": "Guardar la ubicación de cada usuario para avisarle",
        "severidad": "advertencia",
    },
    {
        # Una función real que empieza con «Confirmación»: no se confunde con el análisis de la IA.
        "descripcion": "Antes no se enviaba nada por correo y ahora quiere avisos por correo.",
        "antes": "No mandar correos",
        "ahora": "Confirmación de reserva por correo",
        "severidad": "error",
    },
]


def _turno(falso, orquestador, *contradicciones):
    falso.agregar({"mensaje": "ok", "contradicciones": list(contradicciones)})
    return orquestador.turno("Que saque esa información solo, de Salcobrand y Cruz Verde.")


def test_p004_consistente_no_se_le_pregunta_al_usuario(orquestador, proyecto, falso):
    resultado = _turno(falso, orquestador, P004_CONSISTENTE)
    assert resultado.contradicciones == []
    assert [q for q in proyecto.preguntas if q.origen == "contradiccion"] == []
    assert not [q for q in proyecto.preguntas_abiertas(solo_bloqueantes=True) if not es_de_respaldo(q, proyecto)]
    [descarte] = [e.detalle for e in proyecto.auditoria if e.accion == "contradiccion_descartada"]
    assert descarte.startswith("la misma IA dice que no es una contradicción")


def test_antes_con_el_analisis_de_la_ia_se_descarta_aunque_la_descripcion_no_lo_diga():
    c = ContradiccionDetectada(**{**P004_CONSISTENTE, "descripcion": "Cambió cómo se obtienen los datos."})
    assert motivo_descarte(c) == "«antes» o «ahora» traen el análisis de la IA, no dos afirmaciones que chocan"


@pytest.mark.parametrize("texto", [
    "Lo nuevo es consistente con lo anterior.",
    "La respuesta resulta coherente con la idea inicial.",
    "Ambas cosas son compatibles con lo decidido.",
    "Concuerda con lo que dijo en P-002.",
    "Está alineado con la decisión de no tener cuentas.",
    "Sigue siendo totalmente coherente con el alcance.",
])
def test_frases_de_consistencia_se_descartan(texto):
    assert motivo_descarte(ContradiccionDetectada(descripcion=texto, antes="Solo web", ahora="App y web")) is not None


@pytest.mark.parametrize("real", REALES, ids=["cuentas", "a_mano", "no_es_compatible", "incompatible", "confirmacion_funcion"])
def test_contradicciones_reales_se_siguen_preguntando(orquestador, proyecto, falso, real):
    assert motivo_descarte(ContradiccionDetectada(**real)) is None
    [pregunta] = _turno(falso, orquestador, real).contradicciones
    assert pregunta.origen == "contradiccion"
    assert pregunta.motivo.startswith(f"Antes: «{real['antes']}». Ahora: «{real['ahora']}».")


def test_consistente_y_real_en_el_mismo_turno_solo_queda_la_real(orquestador, proyecto, falso):
    resultado = _turno(falso, orquestador, P004_CONSISTENTE, REALES[0])
    assert [q.texto for q in resultado.contradicciones] == [f"Contradicción: {REALES[0]['descripcion']}"]
