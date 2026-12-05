"""T178 (ensayo 5 Salud Familiar, 5-dic): pendientes de API que no correspondían.
- EP-17 «La lectura se completó (estado 'propuesto')» con "estado_revision": "propuesto" (documento lo acepta) se
  cruzó con examen.estado: «En Datos, agrega 'propuesto' a examen.estado».
- P-001 y P-005 («crea el perfil registrando la autorización del titular») pedían agregar el titular a EP-06.
- P-011 («revocar cualquier resumen del perfil») caía sobre EP-12 (quitar miembro), y P-014 («solo el titular y el
  administrador invitan o retiran cuidadores»), que es lo que sí lo pide, no se leía."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos
from ideator.orquestador import vacios
from ideator.orquestador.permisos import permisos_de_respuesta

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0512b.json").read_text(encoding="utf-8"))
API = ArtefactoApi.model_validate(DATOS["api"])
MODELO = ArtefactoDatos.model_validate(DATOS["datos"])
R = DATOS["respuestas"]


def test_estado_en_texto_aceptado_por_otra_columna_no_es_pendiente():
    assert not [x for x in vacios.valores_fuera(MODELO, API) if x[0] == "EP-17"]


def test_un_valor_que_ninguna_columna_acepta_si_se_senala():
    api = copy.deepcopy(DATOS["api"])
    for ep in api["endpoints"]:
        if ep["id"] == "EP-17":
            ep["respuestas"][0]["cuando"] = "La lectura se completó (estado 'extraviado')."
    assert [x for x in vacios.valores_fuera(MODELO, ArtefactoApi.model_validate(api)) if x[0] == "EP-17" and x[3] == "extraviado"]


def test_titular_como_complemento_no_da_permiso():
    assert permisos_de_respuesta(R["P-001"], API, MODELO) == {}
    assert permisos_de_respuesta(R["P-005"], API, MODELO) == {}


def test_resumen_del_perfil_no_es_quitar_miembro():
    assert "EP-12" not in permisos_de_respuesta(R["P-011"], API, MODELO)


def test_invitan_o_retiran_cuidadores_llega_a_quitar_miembro():
    assert permisos_de_respuesta(R["P-014"], API, MODELO).get("EP-12") == {"Titular del perfil"}


def test_rol_despues_del_verbo_es_objeto():
    faltan = permisos_de_respuesta("El titular solo puede quitar colaboradores.", API, MODELO)
    assert faltan.get("EP-12") == {"Titular del perfil"}
