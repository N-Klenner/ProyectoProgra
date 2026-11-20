"""T58: las contradicciones no se repiten y respetan el máximo de bloqueantes por turno."""

from ideator.esquemas.comunes import Etapa


# Desde T73 una contradicción tiene que citar las dos afirmaciones que chocan.
_CITAS = {"antes": "No quiero cuentas", "ahora": "Quiero que cada usuario guarde sus alertas"}


def _turno_con(falso, orquestador, *contradicciones, preguntas=()):
    falso.agregar({"mensaje": "ok", "contradicciones": list(contradicciones), "preguntas_nuevas": list(preguntas)})
    return orquestador.turno("algo")


def test_una_contradiccion_abierta_no_se_repite(orquestador, proyecto, falso):
    c = {"descripcion": "Dijiste A y luego B", "severidad": "error", **_CITAS}
    _turno_con(falso, orquestador, c)
    segundo = _turno_con(falso, orquestador, c)
    assert segundo.contradicciones == []
    assert len([p for p in proyecto.preguntas if p.origen == "contradiccion"]) == 1


def test_maximo_una_bloqueante_por_turno_entre_preguntas_y_contradicciones(orquestador, proyecto, falso):
    resultado = _turno_con(
        falso, orquestador,
        {"descripcion": "Choque 1", "severidad": "error", **_CITAS},
        {"descripcion": "Choque 2", "severidad": "error", **_CITAS},
        preguntas=[{"texto": "¿Quién la usa?", "bloqueante": True, "motivo": "Define todo"}],
    )
    bloqueantes = [p for p in proyecto.preguntas if p.bloqueante]
    assert [p.texto for p in bloqueantes] == ["¿Quién la usa?"]
    assert len(resultado.contradicciones) == 2  # se registran, pero no bloquean
    assert sum(e.accion == "pregunta_rebajada" for e in proyecto.auditoria) == 2


def test_la_contradiccion_muestra_las_dos_afirmaciones(orquestador, proyecto, falso):
    resultado = _turno_con(falso, orquestador, {"descripcion": "Choque", "severidad": "error", **_CITAS})
    assert resultado.contradicciones[0].bloqueante
    assert resultado.contradicciones[0].motivo == (
        "Antes: «No quiero cuentas». Ahora: «Quiero que cada usuario guarde sus alertas»."
    )


def test_una_advertencia_nunca_bloquea(orquestador, proyecto, falso):
    resultado = _turno_con(falso, orquestador, {"descripcion": "Detalle", "severidad": "advertencia", **_CITAS})
    assert not resultado.contradicciones[0].bloqueante
    assert resultado.contradicciones[0].etapa == Etapa.PRODUCTO
