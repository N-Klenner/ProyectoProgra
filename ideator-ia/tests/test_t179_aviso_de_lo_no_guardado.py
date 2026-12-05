"""T179 (ensayo 5 Salud Familiar, 5-dic): en la Revisión se pidió 3 veces una prueba de error para RN-08.
1. «…y se agregó una prueba de borde para las cuentas de cuidador»: la prueba se descartó (origen no verificable),
   pero la forma impersonal no contaba como afirmación y el mensaje no llevaba el aviso.
2. «Gracias. Esto todavía no quedó guardado»: no decía qué se descartó ni por qué. Ahora dice la prueba y el motivo."""
from __future__ import annotations

from ideator.orquestador import completitud
from ideator.orquestador.orquestador import nombres_no_guardados


def test_forma_impersonal_cuenta_como_afirmacion():
    assert completitud.afirma_cambios("Listo: se agregó una prueba de borde para las cuentas de cuidador.")
    assert completitud.afirma_cambios("Se quitaron las pruebas que no aplican.")
    assert not completitud.afirma_cambios("Se espera que la API responda 409.")


def test_sin_cambios_quita_la_impersonal():
    texto, quitadas = completitud.quitar_registro_no_hecho("Listo: se agregó la prueba de error. Debe responder 409.", False)
    assert quitadas and "se agregó" not in texto


def test_la_prueba_descartada_dice_por_que():
    nombres = nombres_no_guardados(["casos.PR-190: la cita no aparece en RN-08"])
    assert nombres == ["la prueba PR-190 (la cita no aparece en RN-08)"]
    aviso = completitud.aviso_no_guardado(nombres)
    assert "PR-190" in aviso and "RN-08" in aviso
