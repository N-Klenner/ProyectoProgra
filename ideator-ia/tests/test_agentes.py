"""T95: tres agentes (Entrevistador, Constructor y Gestor de pruebas) sobre el mismo orquestador.

Cada agente tiene su prompt, su contexto, lo que puede escribir y, si se configura, su modelo. No se
llaman entre ellos: se comunican por el estado del proyecto (lo aprobado, la fila de preguntas, los
pendientes y los supuestos). Un turno sigue siendo UNA llamada a la IA.
"""

import copy
import json

from conftest import PRUEBAS, completar_hasta

from ideator.config import Config
from ideator.esquemas.comunes import Agente, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.agentes import agente_de_propuesta, agente_de_turno, puede_escribir
from ideator.prompts.constructor import construir_mensajes, contexto_proyecto
from ideator.proveedores import ProveedorFalso, crear_equipo


def _equipo() -> dict[Agente, ProveedorFalso]:
    return {agente: ProveedorFalso() for agente in Agente}


def test_quien_atiende_cada_cosa():
    assert agente_de_turno(Etapa.PRODUCTO) == Agente.ENTREVISTADOR
    # T108: las etapas técnicas las atiende el Constructor, también en la conversación.
    assert agente_de_turno(Etapa.DATOS) == Agente.CONSTRUCTOR
    assert agente_de_turno(Etapa.API) == Agente.CONSTRUCTOR
    assert agente_de_turno(Etapa.FRONTEND) == Agente.CONSTRUCTOR
    assert agente_de_turno(Etapa.ARQUITECTURA) == Agente.CONSTRUCTOR
    assert agente_de_turno(Etapa.REVISION) == Agente.ENTREVISTADOR
    assert agente_de_turno(Etapa.PRUEBAS) == Agente.PRUEBAS
    assert agente_de_propuesta(Etapa.DATOS) == Agente.CONSTRUCTOR
    assert agente_de_propuesta(Etapa.ARQUITECTURA) == Agente.CONSTRUCTOR
    assert agente_de_propuesta(Etapa.PRUEBAS) == Agente.PRUEBAS


def test_lo_que_puede_escribir_cada_agente():
    assert puede_escribir(Agente.PRUEBAS, Etapa.PRUEBAS, Etapa.PRUEBAS)
    assert not puede_escribir(Agente.PRUEBAS, Etapa.PRUEBAS, Etapa.PRODUCTO)
    assert puede_escribir(Agente.CONSTRUCTOR, Etapa.API, Etapa.API)
    assert not puede_escribir(Agente.CONSTRUCTOR, Etapa.PRODUCTO, Etapa.PRODUCTO)  # Producto es del equipo
    assert puede_escribir(Agente.ENTREVISTADOR, Etapa.REVISION, Etapa.DATOS)
    assert not puede_escribir(Agente.ENTREVISTADOR, Etapa.DATOS, Etapa.API)


def test_mensaje_libre_en_producto_lo_responde_el_entrevistador():
    equipo = _equipo()
    proyecto = Proyecto.nuevo("Farmacias", "Comparar farmacias")
    resultado = Orquestador(proyecto, equipo).turno("Es para personas mayores")
    assert resultado.agente == Agente.ENTREVISTADOR
    assert len(equipo[Agente.ENTREVISTADOR].llamadas) == 1
    assert not equipo[Agente.CONSTRUCTOR].llamadas and not equipo[Agente.PRUEBAS].llamadas
    assert equipo[Agente.ENTREVISTADOR].llamadas[0]["sistema"].startswith("Eres el Entrevistador")
    assert proyecto.mensajes[-1].agente == Agente.ENTREVISTADOR and proyecto.mensajes[-2].agente is None


def test_proponer_una_etapa_tecnica_lo_hace_el_constructor():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.PRODUCTO)
    equipo[Agente.CONSTRUCTOR].agregar({"mensaje": "Propongo el modelo.", "artefacto": {"motor": "PostgreSQL 16"}})
    resultado = Orquestador(proyecto, equipo).proponer()
    assert resultado.agente == Agente.CONSTRUCTOR and not equipo[Agente.ENTREVISTADOR].llamadas
    assert equipo[Agente.CONSTRUCTOR].llamadas[0]["sistema"].startswith("Eres el Constructor")
    assert proyecto.etapas[Etapa.DATOS].artefacto["motor"] == "PostgreSQL 16"
    assert proyecto.mensajes[-1].agente == Agente.CONSTRUCTOR


def test_la_etapa_pruebas_es_del_gestor():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    equipo[Agente.PRUEBAS].agregar(
        {"mensaje": "Propuesta.", "artefacto": copy.deepcopy(PRUEBAS)},
        {"mensaje": "Listo.", "cambios": [{"campo": "enfoque", "valor": "Solo funcionales"}]},
    )
    orquestador = Orquestador(proyecto, equipo)
    assert orquestador.proponer().agente == Agente.PRUEBAS
    assert orquestador.turno("Deja solo funcionales en el enfoque").agente == Agente.PRUEBAS
    assert len(equipo[Agente.PRUEBAS].llamadas) == 2 and not equipo[Agente.CONSTRUCTOR].llamadas
    assert equipo[Agente.PRUEBAS].llamadas[0]["sistema"].startswith("Eres el Gestor de pruebas")


def test_el_gestor_no_puede_escribir_otra_etapa():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    equipo[Agente.PRUEBAS].agregar(
        {"mensaje": "x", "cambios": [{"campo": "requisitos_funcionales", "etapa": "producto", "valor": []}]},
    )
    resultado = Orquestador(proyecto, equipo).turno("Borra los requisitos")
    assert len(equipo[Agente.PRUEBAS].llamadas) == 1  # T115: se descarta sin repetir el turno
    assert resultado.campos_descartados == ["producto.requisitos_funcionales: solo se modifica la etapa actual"]
    assert proyecto.etapas[Etapa.PRODUCTO].artefacto["requisitos_funcionales"]


def test_la_auditoria_final_la_hace_el_constructor():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.ARQUITECTURA)
    Orquestador(proyecto, equipo).preparar()
    assert len(equipo[Agente.CONSTRUCTOR].llamadas) == 1 and not equipo[Agente.ENTREVISTADOR].llamadas
    assert equipo[Agente.CONSTRUCTOR].llamadas[0]["sistema"].startswith("Eres el Constructor de ThinkIT, en su revisión final")


def test_un_solo_proveedor_sigue_funcionando_para_los_tres():
    falso = ProveedorFalso()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    resultado = Orquestador(proyecto, falso).turno("Hola")
    assert resultado.agente == Agente.PRUEBAS and len(falso.llamadas) == 1


def test_contexto_del_gestor_es_mas_corto_y_sin_supuestos():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)
    proyecto.agregar_supuesto(Etapa.API, "Paginación de 20")
    general = contexto_proyecto(proyecto, Etapa.PRUEBAS)
    gestor = contexto_proyecto(proyecto, Etapa.PRUEBAS, Agente.PRUEBAS)
    assert "supuestos" not in gestor and "fuentes_de_pruebas" in gestor
    # Los requisitos ya van palabra por palabra en fuentes_de_pruebas: no se repiten en etapas_aprobadas.
    assert "requisitos_funcionales" not in gestor["etapas_aprobadas"]["producto"]
    assert gestor["etapas_aprobadas"]["datos"]["entidades"][1]["atributos"][1] == "cadena_id SMALLINT FK cadena.id"
    assert len(json.dumps(gestor)) < len(json.dumps(general))


def test_arquitectura_recibe_las_pruebas_resumidas():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.PRUEBAS)
    mensajes = construir_mensajes(proyecto, Etapa.ARQUITECTURA, "Hola", agente=Agente.CONSTRUCTOR)
    contexto = json.loads(mensajes[-1]["content"].split("CONTEXTO DEL PROYECTO (JSON):\n", 1)[1].split("\n\nMENSAJE DEL USUARIO", 1)[0])
    resumen = contexto["etapas_aprobadas"]["pruebas"]
    assert resumen["cantidad"] == 7 and resumen["por_tipo"] == {"unitaria": 3, "funcional": 4}
    assert "casos" not in resumen


def test_en_la_revision_un_cambio_a_las_pruebas_pasa_por_la_verificacion_de_origen():
    equipo = _equipo()
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.ARQUITECTURA)
    inventada = {**PRUEBAS["casos"][0], "id": "PR-30", "cita": "Muestra el precio con descuento"}
    equipo[Agente.ENTREVISTADOR].agregar({"mensaje": "Agregué una prueba.", "cambios": [{"campo": "casos", "etapa": "pruebas", "valor": [inventada]}]})
    resultado = Orquestador(proyecto, equipo).turno("Agrega una prueba de descuentos")
    assert resultado.campos_descartados == ["pruebas.casos.PR-30: la cita no aparece en RF-01"]
    assert "PR-30" not in {c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]}


def test_crear_equipo_comparte_el_proveedor_si_no_hay_modelo_propio():
    equipo = crear_equipo(Config(proveedor="lmstudio", lmstudio_modelo="qwen3.5-9b"))
    assert equipo[Agente.ENTREVISTADOR] is equipo[Agente.CONSTRUCTOR] is equipo[Agente.PRUEBAS]


def test_crear_equipo_con_un_modelo_por_agente():
    equipo = crear_equipo(Config(proveedor="lmstudio", lmstudio_modelo="qwen3.5-9b", modelo_entrevistador="qwen3.5-4b"))
    assert equipo[Agente.ENTREVISTADOR].modelo == "qwen3.5-4b"
    assert equipo[Agente.CONSTRUCTOR] is equipo[Agente.PRUEBAS] and equipo[Agente.PRUEBAS].modelo == "qwen3.5-9b"
