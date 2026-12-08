"""T184: rótulo P0 en el alcance, casos de uso (CU) con su columna en la matriz, compatibilidad y eliminación de
datos en la arquitectura, y la matriz con todas las pruebas de cada RF."""

from ideator.esquemas.comunes import Etapa
from ideator.exportar import rangos_de_ids, renderizar, rotulo_alcance, sin_rotulo
from ideator.orquestador.compuertas import (
    TEXTO_SIN_CASOS_USO, TEXTO_SIN_COMPATIBILIDAD, TEXTO_SIN_ELIMINACION, checklist,
)


def test_rotulos_del_alcance():
    assert rotulo_alcance("Reservar horas") == "P0"
    assert rotulo_alcance("P1: Orientación de síntomas") == "P1"
    assert sin_rotulo("P1: Orientación de síntomas") == "Orientación de síntomas"
    assert rotulo_alcance("(P0) Recordatorios") == "P0" and sin_rotulo("(P0) Recordatorios") == "Recordatorios"
    assert rotulo_alcance("Simulación: aviso por WhatsApp") == "Simulación"
    assert rotulo_alcance("Envío de WhatsApp simulado") == "Simulación"
    assert rotulo_alcance("Pantalla ilustrativa de beneficios") == "Ilustrativo"
    assert rotulo_alcance("Comparar precios (opcional)") == "P1"
    # Una palabra que empieza con P no es un rótulo
    assert rotulo_alcance("Pacientes ven su historial") == "P0" and sin_rotulo("Pacientes ven su historial").startswith("Pacientes")


def test_rangos_de_ids():
    assert rangos_de_ids(["PR-003", "PR-001", "PR-002", "PR-007", "PR-002"]) == "PR-001–PR-003, PR-007"
    assert rangos_de_ids(["PR-01", "PR-02"]) == "PR-01, PR-02"
    assert rangos_de_ids([]) == ""


def test_documentos(proyecto_completo):
    docs = renderizar(proyecto_completo)
    espec, arq = docs["especificacion-producto.md"], docs["arquitectura.md"]
    # P0 en el alcance
    assert "- **P0** · " in espec
    # Casos de uso en la sección 6 y su columna en la matriz
    assert "## 6. Recorrido principal y casos de uso" in espec
    assert "| CU-01 | Buscar y comparar un medicamento | U-01 |" in espec
    assert "| RF | Casos de uso | Endpoints | Pantallas | Entidades | Pruebas |" in espec
    # RF-02: además de las que lo citan (PR-03, PR-07), la del endpoint EP-02 (PR-04)
    assert "| RF-02 | CU-01 | EP-02 | PANT-02 | stock_sucursal, sucursal | PR-03, PR-04, PR-07 |" in espec
    # Arquitectura
    assert "### 3.1 Dispositivos y navegadores compatibles" in arq and "Safari 16.4 o superior" in arq
    assert "### 6.1 Eliminación de datos" in arq and "respaldos incluidos" in arq


def test_pendientes_nuevos(proyecto_completo):
    frontend = dict(proyecto_completo.etapas[Etapa.FRONTEND].artefacto)
    frontend["casos_uso"] = []
    proyecto_completo.etapas[Etapa.FRONTEND].artefacto = frontend
    assert TEXTO_SIN_CASOS_USO in checklist(proyecto_completo, Etapa.FRONTEND)

    frontend["casos_uso"] = [{"id": "CU-01", "nombre": "Buscar", "requisitos": ["RF-01"]}]
    faltas = checklist(proyecto_completo, Etapa.FRONTEND)
    assert any(f.startswith("Requisitos sin caso de uso: RF-02") for f in faltas)

    arq = dict(proyecto_completo.etapas[Etapa.ARQUITECTURA].artefacto, compatibilidad=[], eliminacion_datos=[])
    proyecto_completo.etapas[Etapa.ARQUITECTURA].artefacto = arq
    faltas = checklist(proyecto_completo, Etapa.ARQUITECTURA)
    assert TEXTO_SIN_COMPATIBILIDAD in faltas and TEXTO_SIN_ELIMINACION in faltas
