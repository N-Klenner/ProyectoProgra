"""T175 (ensayo 4 Salud Familiar, 5-dic): EP-38 PATCH /alertas/{alerta_id}/leida marca la alerta como leída y no
lleva cuerpo, pero la Revisión lo dejó como pregunta bloqueante «no documenta el cuerpo de la solicitud»."""
from __future__ import annotations

from ideator.preparacion.preparacion import _RUTA_DE_ESTADO


def test_rutas_de_estado():
    for ruta in ("/alertas/{alerta_id}/leida", "/tomas/{toma_id}/tomada", "/avisos/{id}/vistos", "/x/{id}/archivado"):
        assert _RUTA_DE_ESTADO.search(ruta), ruta
    for ruta in ("/perfiles/{perfil_id}/examenes/{examen_id}", "/x/{id}/contenido", "/x/{id}/estado", "/perfiles/{id}/archivar"):
        assert not _RUTA_DE_ESTADO.search(ruta), ruta
