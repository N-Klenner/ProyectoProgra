"""T139: propuestas de pruebas más completas.

- Una regla con varias partes («una sola vez», «solo si…», «; si no…») necesita una prueba por parte.
- Una regla con número necesita los dos lados del límite cuando una prueba de borde ya dice qué pasa.
- Una regla necesita, además del caso normal, uno de borde o de error.
- Una «unitaria» que llama a la API se advierte.
- Con Claude, «Proponer» en Pruebas se arma por partes a la vez: enfoque y datos, y un grupo de elementos por llamada.

Los ejemplos son de rubros distintos a propósito (biblioteca, gimnasio, restaurante, clínica): las reglas se
separan por conectores del idioma, no por palabras de un rubro.
"""

from __future__ import annotations

import json
import threading
import time

from conftest import completar_hasta

from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import Orquestador
from ideator.orquestador.origen import cobertura, faltas_de_cobertura, fuentes_para_la_ia, lado_que_falta, partes_de_regla, problemas_pruebas
from ideator.esquemas.artefactos import CasoPrueba
from ideator.proveedores import ProveedorFalso
from ideator.proveedores.base import ProveedorLLM


# ---------------------------------------------------------------------------
# Partes de una regla
# ---------------------------------------------------------------------------


def test_una_regla_simple_es_una_sola_parte():
    assert partes_de_regla("Un préstamo dura 14 días.") == ["Un préstamo dura 14 días"]
    assert partes_de_regla("Solo sucursales con stock") == ["Solo sucursales con stock"]


def test_las_condiciones_de_una_regla_se_separan_en_rubros_distintos():
    # Biblioteca
    assert partes_de_regla("Un préstamo se puede renovar por 7 días, una sola vez, y solo si nadie reservó el libro.") == [
        "Un préstamo se puede renovar por 7 días, una sola vez", "solo si nadie reservó el libro",
    ]
    # Gimnasio
    assert partes_de_regla("Cada clase admite como máximo 20 personas; si se llena, la reserva queda en lista de espera.") == [
        "Cada clase admite como máximo 20 personas", "si se llena, la reserva queda en lista de espera",
    ]
    # Restaurante
    assert partes_de_regla("Un pedido se puede cancelar hasta 10 minutos después de hecho, salvo que ya esté en preparación.") == [
        "Un pedido se puede cancelar hasta 10 minutos después de hecho", "salvo que ya esté en preparación",
    ]
    # Clínica: dos oraciones
    assert partes_de_regla("Una hora se anula si el paciente no llega en 15 minutos. El paciente queda avisado por correo.") == [
        "Una hora se anula si el paciente no llega en 15 minutos", "El paciente queda avisado por correo",
    ]


def test_un_punto_dentro_de_un_nombre_no_corta_la_regla():
    assert len(partes_de_regla("El archivo config.env no se sube al repositorio")) == 1


def test_la_ia_ve_cada_parte_por_separado_para_citarla():
    proyecto = _con_reglas(["Un préstamo se puede renovar por 7 días, una sola vez, y solo si nadie reservó el libro."])
    fuente = next(f for f in fuentes_para_la_ia(proyecto) if f["id"] == "RN-02")
    assert fuente["citables"] == ["Un préstamo se puede renovar por 7 días, una sola vez", "solo si nadie reservó el libro"]


# ---------------------------------------------------------------------------
# Cobertura más exigente
# ---------------------------------------------------------------------------


def _con_reglas(reglas: list[str]) -> Proyecto:
    proyecto = completar_hasta(Proyecto.nuevo("Caso", "Un caso"), Etapa.FRONTEND)
    producto = proyecto.etapas[Etapa.PRODUCTO].artefacto
    producto["reglas_negocio"] = producto["reglas_negocio"] + [
        {"id": f"RN-{i:02d}", "descripcion": texto} for i, texto in enumerate(reglas, start=2)
    ]
    return proyecto


def _caso(ident: str, origen: str, cita: str, clase: str = "normal", **otros) -> dict:
    return {
        "id": ident, "nombre": ident, "tipo": otros.pop("tipo", "funcional"), "clase": clase, "origen": origen, "cita": cita,
        "dado": otros.pop("dado", "d"), "cuando": otros.pop("cuando", "c"), "entonces": otros.pop("entonces", "e"), **otros,
    }


def _con_pruebas(proyecto: Proyecto, casos: list[dict]) -> Proyecto:
    proyecto.etapas[Etapa.PRUEBAS].artefacto = {"enfoque": "x", "casos": casos, "datos_prueba": []}
    return proyecto


def test_una_prueba_con_la_regla_entera_no_cubre_todas_sus_partes():
    regla = "Un pedido se puede cancelar hasta 10 minutos después de hecho, salvo que ya esté en preparación."
    proyecto = _con_pruebas(_con_reglas([regla]), [
        _caso("PR-01", "RN-02", regla),
        _caso("PR-02", "RN-02", "Un pedido se puede cancelar hasta 10 minutos después de hecho", "borde",
              calculo="12:00 + 10 min = 12:10; 12:10 ≤ 12:10 → se acepta", dado="Pedido de las 12:00", cuando="Cancela a las 12:10",
              entonces="200, se acepta"),
    ])
    faltas = [f for f in faltas_de_cobertura(proyecto) if f.startswith("RN-02")]
    assert "RN-02: la parte «salvo que ya esté en preparación» no tiene prueba." in faltas
    elemento = next(c for c in cobertura(proyecto) if c.id == "RN-02")
    assert elemento.resumen == "1 parte(s) de la regla sin prueba"


def test_cada_parte_con_su_prueba_y_los_dos_lados_no_deja_faltas():
    regla = "Un pedido se puede cancelar hasta 10 minutos después de hecho, salvo que ya esté en preparación."
    proyecto = _con_pruebas(_con_reglas([regla]), [
        _caso("PR-01", "RN-02", "Un pedido se puede cancelar hasta 10 minutos después de hecho", "borde",
              calculo="12:00 + 10 min = 12:10; 12:10 ≤ 12:10 → se acepta", dado="Pedido de las 12:00", cuando="Cancela a las 12:10",
              entonces="200, se acepta"),
        _caso("PR-02", "RN-02", "Un pedido se puede cancelar hasta 10 minutos después de hecho", "borde",
              calculo="12:00 + 11 min = 12:11; 12:11 > 12:10 → se rechaza", dado="Pedido de las 12:00", cuando="Cancela a las 12:11",
              entonces="409, se rechaza y el pedido sigue activo"),
        _caso("PR-03", "RN-02", "salvo que ya esté en preparación", "error", entonces="409, no se cancela"),
    ])
    assert [f for f in faltas_de_cobertura(proyecto) if f.startswith("RN-02")] == []
    assert next(c for c in cobertura(proyecto) if c.id == "RN-02").resumen == ""


def test_regla_solo_con_el_caso_normal_pide_borde_o_error():
    proyecto = _con_pruebas(_con_reglas(["Las reservas se atienden por orden de llegada."]), [
        _caso("PR-01", "RN-02", "Las reservas se atienden por orden de llegada"),
    ])
    faltas = [f for f in faltas_de_cobertura(proyecto) if f.startswith("RN-02")]
    assert len(faltas) == 1 and "solo tiene pruebas del caso en que la regla se cumple" in faltas[0]


def test_limite_con_un_solo_lado_pide_el_otro():
    casos = [CasoPrueba(**_caso("PR-01", "RN-02", "máximo 20 personas", "borde", calculo="20 + 1 = 21; 21 > 20 → se rechaza", entonces="409"))]
    assert lado_que_falta("Cada clase admite como máximo 20 personas", casos) == "acepta"
    casos.append(CasoPrueba(**_caso("PR-02", "RN-02", "máximo 20 personas", "borde", calculo="19 + 1 = 20; 20 ≤ 20 → se acepta", entonces="201")))
    assert lado_que_falta("Cada clase admite como máximo 20 personas", casos) is None


def test_sin_veredicto_no_se_exige_el_otro_lado():
    # «dura 14 días» no acepta ni rechaza nada: el programa no sabe cuál es el otro lado y no lo pide.
    casos = [CasoPrueba(**_caso("PR-01", "RN-02", "dura 14 días", "borde", calculo="2025-03-10 + 14 días = 2025-03-24", entonces="vence el 2025-03-24"))]
    assert lado_que_falta("Un préstamo dura 14 días", casos) is None
    # Ni una regla sin número.
    assert lado_que_falta("Las reservas se atienden por orden de llegada", casos) is None


def test_unitaria_que_llama_a_la_api_se_advierte():
    proyecto = _con_pruebas(_con_reglas(["Cada clase admite como máximo 20 personas."]), [
        _caso("PR-01", "RN-02", "Cada clase admite como máximo 20 personas", "borde", tipo="unitaria",
              cuando="POST /api/v1/reservas con la clase 3", calculo="20 + 1 = 21; 21 > 20 → se rechaza", entonces="409"),
    ])
    advertencias = [d for s, d in problemas_pruebas(proyecto) if s == "advertencia"]
    assert any("PR-01 es unitaria pero llama a la API (POST /" in d for d in advertencias)


def test_regla_con_numero_sin_unitaria_se_advierte():
    proyecto = _con_pruebas(_con_reglas(["Cada clase admite como máximo 20 personas."]), [
        _caso("PR-01", "RN-02", "Cada clase admite como máximo 20 personas", "borde", calculo="20 + 1 = 21; 21 > 20 → se rechaza", entonces="409"),
    ])
    advertencias = [d for s, d in problemas_pruebas(proyecto) if s == "advertencia"]
    assert any(d.startswith("RN-02 fija un número (20)") for d in advertencias)


# ---------------------------------------------------------------------------
# Propuesta por partes
# ---------------------------------------------------------------------------

REGLAS_GIMNASIO = [
    "Cada clase admite como máximo 20 personas.",
    "Una reserva se puede anular hasta 2 horas antes de la clase.",
    "Un socio puede tener como máximo 3 reservas activas.",
    "Las clases se publican con una semana de anticipación.",
    "Un socio con la cuota vencida no puede reservar.",
]


def _base(datos=None) -> dict:
    return {"mensaje": "Armé el plan.", "artefacto": {"enfoque": "Unitarias para las reglas; funcionales para la API.", "datos_prueba": datos or []}}


def _parte(*casos) -> dict:
    return {"mensaje": "Listo.", "casos": list(casos)}


def test_con_pocos_elementos_la_propuesta_sigue_siendo_una_llamada():
    proyecto = completar_hasta(Proyecto.nuevo("Farmacias", "x"), Etapa.FRONTEND)  # 4 elementos
    orq = Orquestador(proyecto, ProveedorFalso(), paralelo=4)
    assert orq._grupos_de_pruebas() == []


def test_sin_llamadas_simultaneas_la_propuesta_sigue_siendo_una_llamada():
    proyecto = _con_reglas(REGLAS_GIMNASIO)  # 9 elementos, pero el proveedor falso no admite paralelo
    assert Orquestador(proyecto, ProveedorFalso())._grupos_de_pruebas() == []


def test_propuesta_por_partes_junta_renumera_y_filtra():
    proyecto = _con_reglas(REGLAS_GIMNASIO)  # RF-01, RF-02, RN-01..RN-06, CB-01 = 9 → grupos de 6 y 3
    falso = ProveedorFalso([
        _base(),
        _parte(
            _caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres"),
            _caso("PR-02", "RN-02", "Cada clase admite como máximo 20 personas", "borde",
                  calculo="20 + 1 = 21; 21 > 20 → se rechaza", dado="Clase con 20 personas (PR-01)", entonces="409"),
            _caso("PR-03", "RN-02", "Los socios pagan con tarjeta"),  # cita falsa: se descarta
        ),
        _parte(_caso("PR-01", "RN-06", "Un socio con la cuota vencida no puede reservar", "error", entonces="403")),
    ])
    orq = Orquestador(proyecto, falso, paralelo=2)
    resultado = orq.proponer()
    casos = proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert [(c["id"], c["origen"]) for c in casos] == [("PR-01", "RF-01"), ("PR-02", "RN-02"), ("PR-03", "RN-06")]
    assert casos[1]["dado"] == "Clase con 20 personas (PR-01)"  # la referencia interna sigue apuntando a la suya
    assert proyecto.etapas[Etapa.PRUEBAS].artefacto["enfoque"].startswith("Unitarias")
    assert resultado.campos_descartados == ["casos.PR-03 (parte 1): la cita no aparece en RN-02"]
    assert "Escribí 3 pruebas para los 9 requisitos, reglas y casos borde." in resultado.mensaje
    # 1 llamada de enfoque y datos + 1 por grupo; cada grupo ve solo sus elementos.
    assert len(falso.llamadas) == 3
    contexto = json.loads(falso.llamadas[2]["mensajes"][-1]["content"].split("CONTEXTO DEL PROYECTO (JSON):\n", 1)[1].split("\n\nMENSAJE DEL USUARIO", 1)[0])
    ids = {f["id"] for f in contexto["fuentes_de_pruebas"] if f["tipo"] not in ("endpoint", "pantalla", "respuesta")}
    assert ids == {"RN-05", "RN-06", "CB-01"}
    assert "RN-05, RN-06, CB-01" in falso.llamadas[2]["mensajes"][-1]["content"]


def test_las_referencias_se_renumeran_dentro_de_su_parte():
    proyecto = _con_reglas(REGLAS_GIMNASIO)
    falso = ProveedorFalso([
        _base(),
        _parte(_caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres")),
        _parte(
            _caso("PR-01", "RN-06", "Un socio con la cuota vencida no puede reservar", "error", entonces="403"),
            _caso("PR-02", "RN-06", "Un socio con la cuota vencida no puede reservar", dado="El socio de PR-01 pagó"),
        ),
    ])
    Orquestador(proyecto, falso, paralelo=2).proponer()
    casos = proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert [c["id"] for c in casos] == ["PR-01", "PR-02", "PR-03"]
    assert casos[2]["dado"] == "El socio de PR-02 pagó"


def test_si_una_parte_falla_se_guarda_el_resto_y_se_dice_que_falta():
    proyecto = _con_reglas(REGLAS_GIMNASIO)
    falso = ProveedorFalso([_base(), _parte(_caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres")), "esto no es JSON"])
    resultado = Orquestador(proyecto, falso, paralelo=2, max_reintentos=0).proponer()
    assert [c["id"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]] == ["PR-01"]
    assert "No alcancé a escribir las pruebas de RN-05, RN-06, CB-01" in resultado.mensaje


def test_las_pruebas_pedidas_por_el_equipo_se_mantienen_y_no_chocan():
    proyecto = _con_reglas(REGLAS_GIMNASIO)
    proyecto.etapas[Etapa.PRUEBAS].artefacto = {"casos": [_caso("PR-01", "usuario", "prueba que no deje reservar dos veces")]}
    falso = ProveedorFalso([_base(), _parte(_caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres")), _parte()])
    Orquestador(proyecto, falso, paralelo=2).proponer()
    casos = proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]
    assert [(c["id"], c["origen"]) for c in casos] == [("PR-02", "RF-01"), ("PR-01", "usuario")]


class _ProveedorLento(ProveedorLLM):
    """Responde según lo que se le pide y tarda 0,3 s por llamada; cuenta cuántas atendió a la vez."""

    nombre = "lento"
    admite_paralelo = True

    def __init__(self) -> None:
        self._candado = threading.Lock()
        self.a_la_vez = 0
        self.maximo = 0

    def generar_json(self, sistema, mensajes, esquema, nombre_esquema) -> str:
        with self._candado:
            self.a_la_vez += 1
            self.maximo = max(self.maximo, self.a_la_vez)
        time.sleep(0.3)
        with self._candado:
            self.a_la_vez -= 1
        texto = mensajes[-1]["content"]
        if "primera parte" in texto:
            return json.dumps(_base())
        pedido = texto.split("solo de ellos: ", 1)[1].split(".", 1)[0]
        primero = pedido.split(", ")[0]
        if primero == "RF-01":
            return json.dumps(_parte(_caso("PR-01", "RF-01", "Sugerencias desde 3 caracteres")))
        return json.dumps(_parte(_caso("PR-01", "RN-06", "Un socio con la cuota vencida no puede reservar", "error", entonces="403")))


def test_con_claude_las_partes_corren_a_la_vez():
    proyecto = _con_reglas(REGLAS_GIMNASIO + ["Una clase sin profesor se suspende.", "Una clase se dicta con al menos 3 inscritos."])
    lento = _ProveedorLento()
    orq = Orquestador(proyecto, lento)  # admite_paralelo: usa IDEATOR_PRUEBAS_PARALELO (4)
    grupos = orq._grupos_de_pruebas()
    assert len(grupos) == 2
    inicio = time.monotonic()
    orq.proponer()
    assert lento.maximo == 2
    assert time.monotonic() - inicio < 0.3 * 3 - 0.1  # base + 2 partes a la vez, no 3 llamadas seguidas
    assert len(orq.llamadas) == 3 and all("segundos" in m for m in orq.llamadas)
    assert [c["origen"] for c in proyecto.etapas[Etapa.PRUEBAS].artefacto["casos"]] == ["RF-01", "RN-06"]
