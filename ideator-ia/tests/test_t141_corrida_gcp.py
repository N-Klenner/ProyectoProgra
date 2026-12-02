"""T141: errores de la corrida de 0 a 100 en ThinkIT publicado en Google Cloud (02-12, Haiku 5.5).

A propósito, los ejemplos son de otros rubros (préstamos de una biblioteca, pedidos de una panadería, un gimnasio):
lo que se prueba es la forma de la falla, no el contenido de la corrida.
"""

from __future__ import annotations

import copy

from conftest import ARTEFACTOS as BASE
from conftest import completar_hasta
from ideator.esquemas.artefactos import ArtefactoArquitectura, ArtefactoDatos
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import coherencia, compuertas
from ideator.orquestador.consistencia import verificar_etapa
from ideator.orquestador.contradicciones import AVISO_ELECCION, elecciones_sin_aplicar

RESTRICCION = "estado debe ser 'pendiente' o 'entregado'"


def _proyecto_con_contradiccion(respuesta: str) -> Proyecto:
    p = Proyecto.nuevo("Pan Diario", "Pedidos de una panadería.")
    p = completar_hasta(p, Etapa.ARQUITECTURA)
    datos = copy.deepcopy(BASE[Etapa.DATOS])
    datos["entidades"][2]["restricciones"] = ["CHECK (cantidad >= 0)", RESTRICCION]
    p.etapas[Etapa.DATOS].artefacto = ArtefactoDatos.model_validate(datos).model_dump(mode="json")
    pregunta = p.agregar_pregunta(
        etapa=Etapa.REVISION,
        texto="Contradicción: la tabla no admite el estado 'anulado'.",
        motivo=f"Antes: «{RESTRICCION}». Ahora: «Un pedido anulado queda en estado 'anulado'». Agregar 'anulado'.",
        opciones=["Vale lo anterior", "Vale lo nuevo"],
        origen="contradiccion",
    )
    pregunta.estado = EstadoPregunta.RESPONDIDA
    pregunta.respuesta = respuesta
    return p


# ---------------------------------------------------------------------------
# Error 1 · «Vale lo nuevo» en la Revisión final no cambiaba la restricción de Datos
# ---------------------------------------------------------------------------


def test_e1_vale_lo_nuevo_con_lo_anterior_todavia_en_datos_es_pendiente_de_datos():
    p = _proyecto_con_contradiccion("Vale lo nuevo: Un pedido anulado queda en estado 'anulado'")
    avisos = [x.descripcion for x in verificar_etapa(p, Etapa.DATOS) if x.descripcion.startswith(AVISO_ELECCION)]
    assert len(avisos) == 1
    assert "P-001" in avisos[0] and RESTRICCION in avisos[0] and "anulado" in avisos[0]
    assert avisos[0] in compuertas.pendientes(p, Etapa.DATOS)


def test_e1_el_aviso_se_puede_dar_por_cumplido_a_mano():
    p = _proyecto_con_contradiccion("Vale lo nuevo")
    aviso = next(x.descripcion for x in verificar_etapa(p, Etapa.DATOS) if x.descripcion.startswith(AVISO_ELECCION))
    assert aviso not in compuertas.no_se_aceptan_a_mano(p, Etapa.DATOS)


def test_e1_con_la_restriccion_corregida_no_hay_aviso():
    p = _proyecto_con_contradiccion("Vale lo nuevo")
    p.etapas[Etapa.DATOS].artefacto["entidades"][2]["restricciones"][1] = "estado debe ser 'pendiente', 'entregado' o 'anulado'"
    assert not elecciones_sin_aplicar(p.preguntas, Etapa.DATOS, p.etapas[Etapa.DATOS].artefacto)


def test_e1_vale_lo_anterior_no_pide_cambiar_nada():
    p = _proyecto_con_contradiccion("Vale lo anterior")
    assert not elecciones_sin_aplicar(p.preguntas, Etapa.DATOS, p.etapas[Etapa.DATOS].artefacto)


def test_e1_una_cita_muy_corta_no_se_busca():
    """«Antes: «sí»» se encontraría por casualidad en cualquier texto."""
    p = _proyecto_con_contradiccion("Vale lo nuevo")
    p.preguntas[0].motivo = "Antes: «cantidad». Ahora: «unidades»."
    assert not elecciones_sin_aplicar(p.preguntas, Etapa.DATOS, p.etapas[Etapa.DATOS].artefacto)


def test_e1_el_prompt_pide_aplicar_la_eleccion_donde_estaba_lo_anterior():
    from ideator.prompts.textos import REGLAS_COMUNES, REGLAS_CONSTRUCTOR

    for reglas in (REGLAS_COMUNES, REGLAS_CONSTRUCTOR):
        assert "responde una contradicción" in reglas and "no la dejes solo en supuestos" in reglas


# ---------------------------------------------------------------------------
# Error 2 · La base de pruebas con otro nombre bloqueaba la generación
# ---------------------------------------------------------------------------


def _arquitectura_con(variables: list[dict]) -> ArtefactoArquitectura:
    ar = copy.deepcopy(BASE[Etapa.ARQUITECTURA])
    ar["variables_entorno"] = [
        {"nombre": "POSTGRES_USER", "servicio": "db", "ejemplo": "biblio", "descripcion": "Usuario"},
        {"nombre": "POSTGRES_PASSWORD", "servicio": "db", "ejemplo": "clave123", "descripcion": "Clave"},
        {"nombre": "POSTGRES_DB", "servicio": "db", "ejemplo": "biblioteca", "descripcion": "Base"},
        *variables,
    ]
    return ArtefactoArquitectura.model_validate(ar)


def _no_calza(ar: ArtefactoArquitectura) -> list[str]:
    return [t for _, t in coherencia.problemas_arranque(ar, "Biblioteca") if "no calza" in t]


def test_e2_variable_de_pruebas_con_otra_base_no_es_error():
    ar = _arquitectura_con([
        {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql://biblio:clave123@db:5432/biblioteca", "descripcion": "App"},
        {"nombre": "TEST_DATABASE_URL", "servicio": "api", "ejemplo": "postgresql://biblio:clave123@db:5432/biblioteca_pruebas", "descripcion": "Pruebas"},
        {"nombre": "DB_URL", "servicio": "api", "ejemplo": "postgresql://biblio:clave123@db:5432/biblioteca_test", "descripcion": "Pruebas"},
    ])
    assert _no_calza(ar) == []


def test_e2_la_base_equivocada_de_la_app_sigue_siendo_error():
    ar = _arquitectura_con([
        {"nombre": "DATABASE_URL", "servicio": "api", "ejemplo": "postgresql://biblio:clave123@db:5432/libros", "descripcion": "App"},
    ])
    assert any("la base «libros»" in t for t in _no_calza(ar))


def test_e2_en_la_de_pruebas_el_usuario_y_la_clave_se_siguen_comparando():
    ar = _arquitectura_con([
        {"nombre": "DATABASE_URL_TEST", "servicio": "api", "ejemplo": "postgresql://otro:clave123@db:5432/biblioteca_test", "descripcion": "Pruebas"},
    ])
    textos = _no_calza(ar)
    assert len(textos) == 1 and "el usuario «otro»" in textos[0] and "biblioteca_test" not in textos[0]


# ---------------------------------------------------------------------------
# Error 3 · Un rango («'Sala 1' a 'Sala 3'») se leía como la lista de valores permitidos
# ---------------------------------------------------------------------------


def _entidad(descripcion: str, restricciones: list[str] | None = None):
    datos = ArtefactoDatos.model_validate({
        "entidades": [{
            "nombre": "sala",
            "atributos": [
                {"nombre": "id", "tipo": "SMALLINT", "pk": True},
                {"nombre": "nombre", "tipo": "VARCHAR(30)", "descripcion": descripcion},
            ],
            "restricciones": restricciones or [],
        }],
    })
    return datos.entidades[0], datos.entidades[0].atributos[1]


def test_e3_un_rango_o_un_ejemplo_no_son_valores_permitidos():
    for descripcion in ("'Sala 1' a 'Sala 3'.", "Desde 'Sala A' hasta 'Sala D'.", "Nombre visible, por ejemplo 'Sala Norte' o 'Sala Sur'."):
        assert coherencia.valores_permitidos(*_entidad(descripcion)) is None, descripcion


def test_e3_una_lista_de_verdad_se_sigue_revisando():
    entidad, atributo = _entidad("Nombre de la sala.", ["nombre debe ser 'Sala Norte' o 'Sala Sur'"])
    assert coherencia.valores_permitidos(entidad, atributo) == {"Sala Norte", "Sala Sur"}
    entidad, atributo = _entidad("nombre IN ('Grande','Chica')")
    assert coherencia.valores_permitidos(entidad, atributo) == {"Grande", "Chica"}


# ---------------------------------------------------------------------------
# Error 4 · «El bloque» (un horario) se leía como «bloqueado», y «No es válido» como aceptación
# ---------------------------------------------------------------------------


def test_e4_el_sustantivo_bloque_no_es_un_rechazo():
    assert coherencia.veredicto("Se acepta: el bloque de las 19:00 cabe en el horario.") == "acepta"
    assert coherencia.veredicto("Es válido y se permite reservar ese bloque.") == "acepta"


def test_e4_bloqueado_y_no_es_valido_son_rechazos():
    assert coherencia.veredicto("La cuenta queda bloqueada.") == "rechaza"
    assert coherencia.veredicto("No es válido: la clase empieza fuera del horario.") == "rechaza"
    assert coherencia._veredicto_del_calculo("20:30 + 60 min > 21:00 → fuera del horario del gimnasio.") == "rechaza"


def test_e4_con_las_dos_pruebas_de_borde_no_falta_el_otro_lado():
    from ideator.esquemas.artefactos import CasoPrueba
    from ideator.orquestador.origen import lado_que_falta

    regla = "Las clases duran 60 minutos y el gimnasio cierra a las 21:00."
    base = {"tipo": "unitaria", "origen": "RN-01", "cita": regla, "cuando": "Se valida la clase"}
    dentro = CasoPrueba.model_validate({
        **base, "id": "PR-01", "nombre": "Clase de 20:00 cabe", "clase": "borde", "dado": "Inicio 20:00",
        "calculo": "20:00 + 60 min = 21:00; 21:00 ≤ 21:00 → el bloque cabe en el horario.",
        "entonces": "Es válido: el bloque termina justo al cierre. Se permite crear la clase.",
    })
    fuera = CasoPrueba.model_validate({
        **base, "id": "PR-02", "nombre": "Clase de 20:30 no cabe", "clase": "borde", "dado": "Inicio 20:30",
        "calculo": "20:30 + 60 min > 21:00 → fuera del horario.",
        "entonces": "No es válido: el bloque termina después del cierre.",
    })
    assert lado_que_falta(regla, [dentro, fuera]) is None
    assert lado_que_falta(regla, [fuera]) == "acepta"
