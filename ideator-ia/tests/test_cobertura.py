"""T107: en Producto, ThinkIT no se queda sin preguntas mientras falte algo del checklist.

T129: el programa ya no trae preguntas escritas por campo. Decide QUÉ falta y la IA formula la pregunta (en el
turno, con «siguiente_falta», o en una consulta corta). Si la consulta falla, sale una sola pregunta de
respaldo, igual para cualquier falta. Estas pruebas usan esa pregunta de respaldo (el proveedor falso no
contesta la consulta) y, al final, una IA que sí la formula.

Pedido de Nico: que la lista de preguntas de respaldo no se ajuste a un caso en particular («podríamos acabar
en un overfitting»). Por eso estas pruebas:
- comprueban que la lista sale del checklist de Producto (una pregunta por cada falta posible, ninguna de más);
- comprueban que no trae vocabulario de ningún rubro (ni del caso de farmacias ni de los de abajo);
- corren la misma conversación en tres productos distintos al de farmacias (citas de una peluquería, préstamos
  de una biblioteca escolar y gastos compartidos de un departamento) y verifican que el programa hace las
  mismas preguntas genéricas, cada una una sola vez, y que siempre termina (sin loops);
- verifican que se respeta la lógica de cada etapa: solo actúa en Producto.
"""

from __future__ import annotations

import json
import re
import unicodedata

import pytest

from ideator.esquemas.artefactos import ArtefactoProducto
from ideator.esquemas.comunes import EstadoPregunta, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador, cola
from ideator.orquestador.cobertura import (
    CAMPOS_COBERTURA,
    TEXTO_RESPALDO,
    Falta,
    es_de_respaldo,
    siguiente_falta,
    texto_de_respaldo,
)
from ideator.orquestador.compuertas import checklist, pendientes
from ideator.prompts.constructor import construir_sistema
from ideator.prompts.textos import PRIORIDADES_PRODUCTO
from ideator.proveedores import ProveedorFalso

from conftest import PRODUCTO, completar_hasta

# ---------------------------------------------------------------------------
# La lista sale del checklist de Producto
# ---------------------------------------------------------------------------


def _vacio(campo: str):
    return [] if isinstance(PRODUCTO.get(campo), list) or campo not in PRODUCTO else None


def test_hay_una_pregunta_para_cada_falta_posible_del_checklist_y_ninguna_de_mas():
    exigidos = set()
    for campo in ArtefactoProducto.model_fields:
        proyecto = Proyecto.nuevo("P", "idea")
        artefacto = dict(PRODUCTO)
        artefacto[campo] = _vacio(campo)
        proyecto.etapas[Etapa.PRODUCTO].artefacto = artefacto
        if checklist(proyecto, Etapa.PRODUCTO):
            exigidos.add(campo)
    assert exigidos == {campo for campo, _ in CAMPOS_COBERTURA}


def test_el_orden_es_el_de_las_prioridades_de_la_etapa_con_el_nombre_al_final():
    campos = [campo for campo, _ in CAMPOS_COBERTURA]
    assert campos.index("usuarios") < campos.index("plataformas") < campos.index("nombre_producto")
    assert campos[-1] == "nombre_producto"
    assert "13. El nombre del producto." in PRIORIDADES_PRODUCTO


def test_la_pregunta_de_respaldo_es_corta_de_un_punto_y_sin_jerga():
    jerga = {"api", "mvp", "backend", "frontend", "endpoint", "login", "requisito", "checklist", "crud", "b2b"}
    for campo, que_falta in CAMPOS_COBERTURA:
        texto = texto_de_respaldo(Falta(campo, que_falta))
        assert texto.startswith("¿") and texto.count("?") == 1 and texto.endswith("?")
        assert len(texto.split()) < 18, texto
        palabras = set(re.findall(r"\w+", texto.lower()))
        assert not palabras & jerga, texto


def test_una_sola_plantilla_para_cualquier_falta():
    # T129: nada de preguntas, opciones ni orientaciones escritas por campo.
    assert TEXTO_RESPALDO.count("{") == 1


# ---------------------------------------------------------------------------
# Sin vocabulario de un caso
# ---------------------------------------------------------------------------

VOCABULARIO_DE_CASOS = {
    # caso de farmacias (el que se usó para probar a mano)
    "farmacia", "remedio", "medicamento", "stock", "precio", "receta", "sucursal", "bioequivalente",
    "salcobrand", "cruz", "comuna", "santiago",
    # los tres casos de estas pruebas
    "peluqueria", "corte", "hora", "cita", "biblioteca", "libro", "prestamo", "alumno", "gasto", "deuda",
    "departamento", "arriendo",
    # otros rubros típicos
    "tienda", "producto", "cliente", "pedido", "pago", "reserva", "curso", "paciente",
}
# «producto» es la palabra genérica para lo que el equipo construye: la usan todas las preguntas.
PERMITIDAS = {"producto"}


def _plano(texto: str) -> set[str]:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return {re.sub(r"(es|s)$", "", w) for w in re.findall(r"[a-z]+", sin_tildes)} | set(re.findall(r"[a-z]+", sin_tildes))


def test_las_faltas_no_traen_vocabulario_de_ningun_rubro():
    for _, que_falta in CAMPOS_COBERTURA:
        texto = " ".join([TEXTO_RESPALDO, que_falta])
        assert not (_plano(texto) & (VOCABULARIO_DE_CASOS - PERMITIDAS)), texto


def test_lo_nuevo_del_prompt_tampoco():
    # Solo lo que agrega T107: las prioridades 7 a 13, la regla de seguir preguntando y el cierre del prompt.
    # (Las prioridades 1 a 6 y la guía ya existían y traen ejemplos genéricos de T53 y T81.)
    sistema = construir_sistema(Etapa.PRODUCTO)
    nuevo = [
        PRIORIDADES_PRODUCTO[PRIORIDADES_PRODUCTO.index("  7."):],
        sistema[sistema.index("- Mientras falte"):].split("\n- ")[0],
        sistema[sistema.index("Mientras falte algo de lo anterior"):],
    ]
    for texto in nuevo:
        assert not (_plano(texto) & (VOCABULARIO_DE_CASOS - PERMITIDAS)), texto


# ---------------------------------------------------------------------------
# La misma conversación en tres productos distintos
# ---------------------------------------------------------------------------

DOMINIOS = {
    "peluqueria": {
        "idea": "Tengo una peluquería y la gente me pide hora por WhatsApp. Se me cruzan las citas y pierdo clientes.",
        "respuestas": {
            "problema": "Las citas se me cruzan porque las anoto a mano.",
            "usuarios": "Los clientes que piden hora y yo, que atiendo.",
            "contexto": "En el local, sobre todo los fines de semana.",
            "plataformas": "En el celular",
            "resultados_esperados": "Que no se crucen citas en un mes.",
            "mvp_incluye": "Pedir hora y ver mis citas del día.",
            "mvp_excluye": "Pagos en línea.",
            "recorrido_principal": "El cliente elige día, elige hora y confirma.",
            "requisitos_funcionales": "Pedir una hora libre.",
            "criterios": "Que no deje elegir una hora ya tomada.",
            "casos_borde": "Si la hora se tomó mientras elegía, que le avise.",
            "resumen": "Una agenda de citas para mi peluquería.",
            "nombre_producto": "Agenda Corte.",
        },
    },
    "biblioteca": {
        "idea": "En la biblioteca del colegio anotamos los préstamos en un cuaderno y se pierden libros.",
        "respuestas": {
            "problema": "No sabemos quién tiene cada libro.",
            "usuarios": "La bibliotecaria y los alumnos.",
            "contexto": "En el colegio, durante el año escolar.",
            "plataformas": "En el navegador web",
            "resultados_esperados": "Perder menos de 5 libros al año.",
            "mvp_incluye": "Registrar préstamos y devoluciones.",
            "mvp_excluye": "Multas.",
            "recorrido_principal": "Busca el libro, anota el alumno y guarda.",
            "requisitos_funcionales": "Registrar un préstamo.",
            "criterios": "Que quede la fecha de devolución.",
            "casos_borde": "Si el libro ya está prestado, que no lo deje prestar.",
            "resumen": "Un registro de préstamos para la biblioteca escolar.",
            "nombre_producto": "Presta Libros.",
        },
    },
    "gastos": {
        "idea": "Vivo con tres amigos y nunca sabemos quién le debe a quién de las cuentas del departamento.",
        "respuestas": {
            "problema": "No sabemos quién le debe a quién.",
            "usuarios": "Los que viven en el departamento.",
            "contexto": "Cada mes, cuando llegan las cuentas.",
            "plataformas": "En varios",
            "resultados_esperados": "Cerrar el mes sin discusiones.",
            "mvp_incluye": "Anotar un gasto y ver los saldos.",
            "mvp_excluye": "Transferencias desde la app.",
            "recorrido_principal": "Anota el gasto, elige entre quiénes se divide y ve el saldo.",
            "requisitos_funcionales": "Anotar un gasto compartido.",
            "criterios": "Que el saldo se divida en partes iguales.",
            "casos_borde": "Si alguien se va del departamento, que su saldo quede visible.",
            "resumen": "Una app para dividir los gastos del departamento.",
            "nombre_producto": "Cuentas Claras.",
        },
    },
}


def _valor(campo: str, texto: str, criterios: list[str] | None = None):
    """Lo que registraría la IA con la respuesta del usuario (con su forma en el esquema)."""
    if campo == "usuarios":
        return [{"id": "U-01", "nombre": texto}]
    if campo == "resultados_esperados":
        return [{"criterio": "Propósito", "meta": texto}]
    if campo == "requisitos_funcionales":
        return [{"id": "RF-01", "descripcion": texto.rstrip("."), "criterios_aceptacion": criterios or []}]
    if campo == "casos_borde":
        return [{"situacion": texto, "comportamiento": texto}]
    if campo in ("plataformas", "mvp_incluye", "mvp_excluye", "recorrido_principal"):
        return [texto]
    return texto


class IAQueNoPregunta(ProveedorFalso):
    """Como el modelo local de la captura de Nico: registra lo que le responden, pero no agrega preguntas.

    Con `registra=False` ni siquiera registra (el peor caso): sirve para ver que no hay loops.
    """

    def __init__(self, dominio: dict, registra: bool = True, proyecto: Proyecto | None = None) -> None:
        super().__init__()
        self.dominio, self.registra, self.proyecto = dominio, registra, proyecto

    def generar_json(self, sistema, mensajes, esquema, nombre_esquema):
        self.llamadas.append({"sistema": sistema, "mensajes": mensajes})
        final = mensajes[-1]["content"]
        cambios = []
        encontrado = re.search(r"Respuesta a (P-\d+) \(«(.+?)»\): (.+)$", final.split("MENSAJE DEL USUARIO:\n")[-1], re.S)
        if nombre_esquema == "consulta_cobertura":
            return "{}"  # no formula: sale la pregunta de respaldo
        if self.registra and encontrado:
            respuesta = encontrado.group(3).strip()
            campo = (self.proyecto.pregunta(encontrado.group(1)).campo_afectado or "") if self.proyecto else ""
            if campo and "." not in campo:
                cambios.append({"campo": campo, "valor": _valor(campo, respuesta), "respaldo": respuesta})
            elif campo.startswith("requisitos_funcionales."):
                rf = self.dominio["respuestas"]["requisitos_funcionales"]
                cambios.append({"campo": "requisitos_funcionales", "respaldo": respuesta,
                                "valor": _valor("requisitos_funcionales", rf, [respuesta])})
        if "MENSAJE DEL USUARIO:\nEste es el primer turno" in final:
            # El primer turno siempre trae al menos una pregunta (se exige desde T53).
            return json.dumps({"mensaje": "Hola.", "preguntas_nuevas": [{"texto": "¿Para quién es?", "bloqueante": False}]})
        return json.dumps({"mensaje": "Registrado.", "cambios": cambios}, ensure_ascii=False)


def _conversar(dominio: dict, registra: bool = True, max_turnos: int = 40):
    proyecto = Proyecto.nuevo("Proyecto de prueba", dominio["idea"])
    ia = IAQueNoPregunta(dominio, registra, proyecto)
    orq = Orquestador(proyecto, ia)
    orq.iniciar()
    hechas = []
    for _ in range(max_turnos):
        actual = cola.en_pantalla(proyecto, Etapa.PRODUCTO)
        if actual is None:
            break
        hechas.append(actual.texto)
        campo = actual.campo_afectado or ""
        clave = "criterios" if campo.startswith("requisitos_funcionales.") else campo
        respuesta = dominio["respuestas"].get(clave, "Lo que se haga normalmente.")
        orq.responder(actual.id, respuesta)
    else:
        pytest.fail("La conversación no terminó: hay un loop de preguntas.")
    return proyecto, hechas


@pytest.mark.parametrize("nombre", sorted(DOMINIOS))
def test_con_una_ia_que_no_pregunta_igual_se_completa_producto(nombre):
    proyecto, hechas = _conversar(DOMINIOS[nombre])
    assert pendientes(proyecto, Etapa.PRODUCTO) == []
    # Cada pregunta se hizo una sola vez.
    assert len(hechas) == len(set(hechas))
    assert any(es_de_respaldo(q, proyecto) for q in proyecto.preguntas)


def test_las_preguntas_son_las_mismas_en_los_tres_productos():
    """Lo genérico no depende del rubro: solo cambia la de criterios, que cita el requisito del usuario."""
    secuencias = {}
    for nombre, dominio in DOMINIOS.items():
        _, hechas = _conversar(dominio)
        secuencias[nombre] = [t for t in hechas if not t.startswith("¿Me cuentas cómo comprobarías")]
        criterio = next(t for t in hechas if t.startswith("¿Me cuentas cómo comprobarías"))
        assert dominio["respuestas"]["requisitos_funcionales"].rstrip(".") in criterio
    assert len({tuple(s) for s in secuencias.values()}) == 1


@pytest.mark.parametrize("nombre", sorted(DOMINIOS))
def test_si_la_ia_no_registra_nada_no_hay_loop(nombre):
    proyecto, hechas = _conversar(DOMINIOS[nombre], registra=False)
    # Se pregunta cada campo exigido una vez (más la del primer turno) y se detiene.
    assert len(hechas) == len(CAMPOS_COBERTURA) + 1
    assert cola.en_pantalla(proyecto, Etapa.PRODUCTO) is None
    assert siguiente_falta(proyecto) is None
    # Lo que falta queda en «Para aprobar»: el owner decide (T92).
    assert pendientes(proyecto, Etapa.PRODUCTO)


# ---------------------------------------------------------------------------
# Respeta lo que hace la IA y la lógica de cada etapa
# ---------------------------------------------------------------------------


def test_si_la_ia_pregunta_no_se_agrega_nada(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok", "preguntas_nuevas": [{"texto": "¿Quiénes lo usan?", "bloqueante": False}]})
    resultado = orquestador.turno("hola")
    assert [q.texto for q in resultado.preguntas_nuevas] == ["¿Quiénes lo usan?"]


def test_un_campo_que_la_ia_ya_pregunto_no_se_repite(orquestador, proyecto, falso):
    hecha = proyecto.agregar_pregunta(etapa=Etapa.PRODUCTO, texto="¿Para qué problema es?", campo_afectado="problema")
    hecha.estado, hecha.respuesta = EstadoPregunta.RESPONDIDA, "No sé"
    falso.agregar({"mensaje": "ok"})
    resultado = orquestador.turno("hola")
    assert [q.campo_afectado for q in resultado.preguntas_nuevas] == ["usuarios"]


def test_solo_agrega_una_y_queda_en_pantalla(orquestador, proyecto, falso):
    falso.agregar({"mensaje": "ok"})
    resultado = orquestador.turno("hola")
    assert len(resultado.preguntas_nuevas) == 1
    assert orquestador.en_pantalla() is resultado.preguntas_nuevas[0]
    assert not resultado.preguntas_nuevas[0].bloqueante
    # T137 (error 13): después se pide la orientación de la de respaldo en otra consulta corta.
    acciones = [e.accion for e in proyecto.auditoria if e.accion != "orientacion_pedida"]
    assert acciones[-2:] == ["pregunta_de_cobertura", "pregunta_de_respaldo"]


def test_con_producto_completo_no_agrega(orquestador, proyecto, falso):
    proyecto.etapas[Etapa.PRODUCTO].artefacto = dict(PRODUCTO)
    falso.agregar({"mensaje": "ok"})
    assert orquestador.turno("hola").preguntas_nuevas == []


@pytest.mark.parametrize("etapa", [Etapa.DATOS, Etapa.API, Etapa.FRONTEND])
def test_en_las_etapas_tecnicas_no_pregunta_lo_que_propone_el_constructor(proyecto, falso, etapa):
    completar_hasta(proyecto, etapa)
    proyecto.etapas[etapa].artefacto = {}
    falso.agregar({"mensaje": "ok"})
    resultado = Orquestador(proyecto, falso).turno("hola")
    assert resultado.preguntas_nuevas == []
    assert pendientes(proyecto, etapa)  # lo que falta lo propone el Constructor («Proponer»)


def test_un_mensaje_que_no_se_entiende_no_agrega_preguntas(orquestador, proyecto):
    resultado = orquestador.turno("asdasdasd")
    assert not resultado.entendido and resultado.preguntas_nuevas == []
    assert proyecto.preguntas == []


def test_el_prompt_ya_no_invita_a_detenerse():
    sistema = construir_sistema(Etapa.PRODUCTO)
    assert "se puede aprobar sin todo lo anterior" not in sistema
    assert "la etapa no está lista" in sistema
