"""T85: los diagramas Mermaid de los .md exportados aceptan etiquetas con paréntesis y otros símbolos."""

from ideator.esquemas import ArtefactoFrontend
from ideator.exportar import _etiqueta, _id_nodo, mermaid_navegacion


def _frontend(navegacion, pantallas=None):
    return ArtefactoFrontend.model_validate(
        {
            "plataforma": "Android",
            "pantallas": pantallas
            or [{"id": "PANT-02", "nombre": "Elegir comuna"}, {"id": "PANT-03", "nombre": "Resultados (por precio)"}],
            "navegacion": navegacion,
        }
    )


def test_la_etiqueta_de_la_flecha_va_entre_comillas():
    codigo = mermaid_navegacion(
        _frontend([{"desde": "PANT-03", "hacia": "PANT-02", "disparador": "EP-03 responde 422 (ubicación fuera de la RM)"}])
    )
    assert 'PANT_03 -->|"EP-03 responde 422 (ubicación fuera de la RM)"| PANT_02' in codigo


def test_etiqueta_quita_solo_lo_que_rompe_las_comillas():
    assert _etiqueta('Ver "detalle" | sitio\n(1) `x`') == "Ver 'detalle' sitio (1) x"


def test_ids_reservados_de_mermaid():
    assert _id_nodo("end") == "n_end"
    assert _id_nodo("Click") == "n_Click"
    assert _id_nodo("PANT-01") == "PANT_01"
    codigo = mermaid_navegacion(
        _frontend([{"desde": "end", "hacia": "PANT-02", "disparador": "volver"}], [{"id": "PANT-02", "nombre": "Comuna"}])
    )
    assert "n_end((" in codigo and "n_end -->" in codigo
