"""T171 (ensayo 3 Salud Familiar, 4-dic): P-018 dio al titular «cargar y corregir exámenes y recetas, configurar
medicamentos y registrar tomas» (y, con el administrador, «invitar o retirar cuidadores»), pero la IA agregó el titular
solo a dos endpoints. EP-18 a EP-21, EP-28 a EP-33, EP-11 y EP-14 siguieron sin él; Arquitectura lo dejó «pendiente
en la etapa API» y Pruebas esperó 403 para el titular (PR-44, PR-109, PR-139, PR-147)."""
from __future__ import annotations

import json
from pathlib import Path

from test_t168_valor_permitido_en_datos import en_api

from ideator.esquemas.artefactos import ArtefactoApi, ArtefactoDatos
from ideator.esquemas.comunes import EstadoEtapa, EstadoPregunta, Etapa
from ideator.orquestador import Orquestador
from ideator.orquestador.consistencia import verificar_etapa
from ideator.orquestador.permisos import _clave_de_rol, permisos_de_respuesta, permisos_sin_aplicar, roles_pedidos
from ideator.proveedores import ProveedorFalso

DATOS = json.loads((Path(__file__).parent / "datos" / "salud_familiar_0412c_api.json").read_text(encoding="utf-8"))
P018 = ("También el colaborador, y también el titular: los tres pueden cargar y corregir exámenes y recetas, configurar "
        "medicamentos y registrar tomas. Lo que solo pueden hacer titular y administrador es invitar o retirar cuidadores, "
        "archivar el perfil y ver la auditoría. Un colaborador solo revoca los resúmenes que él creó.")
ESPERADOS = {"EP-11", "EP-14", "EP-18", "EP-19", "EP-20", "EP-21", "EP-28", "EP-29", "EP-30", "EP-31", "EP-32", "EP-33"}
TITULAR = "Titular del perfil"


def _api():
    return ArtefactoApi.model_validate(DATOS["api"]), ArtefactoDatos.model_validate(DATOS["datos"])


def test_la_respuesta_del_ensayo_da_el_titular_a_esos_endpoints():
    api, datos = _api()
    faltan = permisos_de_respuesta(P018, api, datos)
    assert set(faltan) == ESPERADOS
    assert all(roles == {TITULAR} for roles in faltan.values())


def test_no_toca_lo_que_la_respuesta_no_da():
    api, datos = _api()
    faltan = permisos_de_respuesta(P018, api, datos)
    assert "EP-13" not in faltan  # cambiar de rol (PATCH miembros) no está en la respuesta
    assert "EP-50" not in faltan  # archivar un examen: solo el administrador (P-017)
    assert "EP-38" not in faltan  # alertas


def test_lo_negado_no_se_agrega():
    api, datos = _api()
    assert permisos_de_respuesta("El titular no puede corregir exámenes ni recetas.", api, datos) == {}


def test_otras_respuestas_del_ensayo_no_dan_falsos():
    api, datos = _api()
    for texto in (
        "Sí. El titular (el adulto mayor) puede tener su propia cuenta con correo y contraseña, pero no es obligatorio al inicio.",
        "1) Carolina crea su cuenta. 2) Crea el perfil de Jorge. 3) Invita a Diego como colaborador y a Jorge para vincular su cuenta como titular.",
        "Cualquier miembro del perfil: administrador, colaborador y titular. El administrador puede revocar cualquier enlace; los demás, solo los que crearon.",
    ):
        assert permisos_de_respuesta(texto, api, datos) == {}, texto


def test_clave_de_rol():
    assert _clave_de_rol("Titular del perfil") == "titular"
    assert _clave_de_rol("Cuidador colaborador") == "colaborador"
    assert _clave_de_rol("Cuidador administrador") == "administrador"


def test_queda_como_pendiente_con_lo_que_hay_que_escribir():
    p = en_api()
    pregunta = p.agregar_pregunta(etapa=Etapa.API, texto="¿Puede el colaborador subir exámenes?")
    pregunta.estado, pregunta.respuesta = EstadoPregunta.RESPONDIDA, P018
    textos = [x.descripcion for x in verificar_etapa(p, Etapa.API)]
    assert any("P-" in t and "Agrega Titular del perfil a los roles de EP-11, EP-14, EP-18" in t for t in textos)


def test_al_responder_en_la_api_se_agrega_solo():
    p = en_api()
    pregunta = p.agregar_pregunta(etapa=Etapa.API, texto="¿Puede el colaborador subir exámenes o solo el administrador?")
    falso = ProveedorFalso([{"mensaje": "Registré que el titular también puede cargar exámenes.", "cambios": []}])
    Orquestador(p, falso).responder(pregunta.id, P018)
    eps = {e["id"]: e for e in p.etapas[Etapa.API].artefacto["endpoints"]}
    assert all(TITULAR in eps[i]["roles"] for i in ESPERADOS)
    assert TITULAR not in eps["EP-13"]["roles"]
    assert permisos_sin_aplicar(p.preguntas, *_api_de(p)) == []


def test_pedirlo_en_el_chat_lo_agrega_aunque_la_api_este_aprobada():
    p = en_api()
    p.etapas[Etapa.API].estado = EstadoEtapa.APROBADA
    p.etapas[Etapa.FRONTEND].estado = EstadoEtapa.EN_CURSO
    p.etapa_actual = Etapa.FRONTEND
    falso = ProveedorFalso([{"mensaje": "Eso es de la API.", "cambios": []}])
    Orquestador(p, falso).turno("Agrega Titular del perfil a los roles de EP-28 y EP-29.")
    eps = {e["id"]: e for e in p.etapas[Etapa.API].artefacto["endpoints"]}
    assert TITULAR in eps["EP-28"]["roles"] and TITULAR in eps["EP-29"]["roles"]
    assert p.etapas[Etapa.API].estado == EstadoEtapa.APROBADA


def test_roles_pedidos_lee_el_mensaje():
    api, _ = _api()
    assert roles_pedidos("agrega titular del perfil a los roles de EP-18, EP-19 y EP-99", api) == {"EP-18": {TITULAR}, "EP-19": {TITULAR}}
    assert roles_pedidos("¿quién puede ver EP-18?", api) == {}


def _api_de(p):
    return ArtefactoApi.model_validate(p.etapas[Etapa.API].artefacto), ArtefactoDatos.model_validate(p.etapas[Etapa.DATOS].artefacto)
