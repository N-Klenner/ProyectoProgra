"""T73: solo se le pregunta al usuario una contradicción real, con las dos afirmaciones que chocan.

Reproduce P-004 de la prueba de Nico: «Contradicción: El usuario reafirma el problema de comparar precios
y verificar stock, lo cual ya estaba registrado. No hay contradicción real, solo confirmación.», con la
sugerencia «No requiere acción correctiva.».
"""

import pytest

from ideator.orquestador.cobertura import es_de_respaldo  # T107: la pregunta de cobertura no es de la IA
from ideator.esquemas.respuestas import ContradiccionDetectada
from ideator.orquestador.contradicciones import motivo_descarte, opciones

P004 = {
    "descripcion": (
        "El usuario reafirma el problema de comparar precios y verificar stock, lo cual ya estaba registrado. "
        "No hay contradicción real, solo confirmación."
    ),
    "sugerencia": "No requiere acción correctiva.",
    "severidad": "error",
}

REAL = {
    "descripcion": "Antes no quería cuentas y ahora pide que cada usuario guarde alertas.",
    "antes": "No quiero que haya cuentas",
    "ahora": "Quiero que me avise cuando baje el precio de mis remedios guardados",
    "severidad": "error",
}


def _turno(falso, orquestador, *contradicciones):
    falso.agregar({"mensaje": "ok", "contradicciones": list(contradicciones)})
    return orquestador.turno("Las farmacias publican precios y stock; quiero comparar precios y ver stock.")


def test_p004_no_se_le_pregunta_al_usuario(orquestador, proyecto, falso):
    resultado = _turno(falso, orquestador, P004)
    assert resultado.contradicciones == []
    assert [q for q in proyecto.preguntas if not es_de_respaldo(q, proyecto)] == []
    descartes = [e.detalle for e in proyecto.auditoria if e.accion == "contradiccion_descartada"]
    assert len(descartes) == 1 and descartes[0].startswith("la misma IA dice que no es una contradicción")


def test_p004_se_descarta_aunque_traiga_las_dos_citas(orquestador, proyecto, falso):
    con_citas = {**P004, "antes": "Comparar precios", "ahora": "Ver el stock de cada local"}
    assert _turno(falso, orquestador, con_citas).contradicciones == []


@pytest.mark.parametrize("texto", [
    "No es una contradicción, el usuario solo aclara.",
    "Es una confirmación de lo anterior.",
    "Sin contradicción: coincide con lo registrado.",
    "No existe ninguna contradicción.",
    "Solo una reafirmación del alcance.",
])
def test_frases_con_que_la_ia_descarta_su_propia_contradiccion(texto):
    assert motivo_descarte(ContradiccionDetectada(descripcion=texto, antes="a", ahora="b")) is not None


def test_sin_las_dos_afirmaciones_se_descarta(orquestador, proyecto, falso):
    sin_antes = {**REAL, "antes": ""}
    assert _turno(falso, orquestador, sin_antes).contradicciones == []
    assert any("no cita las dos afirmaciones" in e.detalle for e in proyecto.auditoria)


def test_dos_afirmaciones_iguales_son_una_confirmacion():
    igual = ContradiccionDetectada(
        descripcion="Cambió lo que quiere comparar.",
        antes="Comparar precios y verificar stock", ahora="comparar precios y verificar el stock",
    )
    assert motivo_descarte(igual) == "las dos afirmaciones dicen lo mismo"


def test_una_contradiccion_real_se_pregunta_con_las_dos_afirmaciones(orquestador, proyecto, falso):
    resultado = _turno(falso, orquestador, REAL)
    [pregunta] = resultado.contradicciones
    assert pregunta.texto == f"Contradicción: {REAL['descripcion']}"
    assert pregunta.motivo == (
        "Antes: «No quiero que haya cuentas». "
        "Ahora: «Quiero que me avise cuando baje el precio de mis remedios guardados»."
    )
    assert pregunta.opciones == [
        "Vale lo anterior: No quiero que haya cuentas",
        "Vale lo nuevo: Quiero que me avise cuando baje el precio de mis remedios guardados",
    ]


def test_una_real_que_dice_no_es_consistente_no_se_descarta():
    real = ContradiccionDetectada(
        descripcion="Mostrar un gráfico de precios no es consistente con guardar solo el último precio.",
        antes="Solo guardamos el último precio", ahora="Quiero ver un gráfico de cómo cambió el precio",
    )
    assert motivo_descarte(real) is None


def test_opciones_largas_se_acortan():
    larga = ContradiccionDetectada(descripcion="x", antes="a" * 120, ahora="b" * 10)
    assert opciones(larga) == ["Vale lo anterior", "Vale lo nuevo"]


def test_el_prompt_pide_las_dos_afirmaciones(orquestador, proyecto, falso):
    _turno(falso, orquestador)
    sistema = falso.llamadas[-1]["sistema"]
    assert '"antes"' in sistema and '"ahora"' in sistema
    assert "NO es una contradicción" in sistema
