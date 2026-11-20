"""T81: definiciones exactas del dominio y «Dónde» en los casos borde."""

from ideator.esquemas.comunes import Etapa
from ideator.exportar import renderizar
from ideator.preparacion.preparacion import vacios_estructurales
from ideator.prompts.textos import ETAPAS, SISTEMA_PREPARACION


def test_definiciones_van_antes_de_las_reglas(proyecto_completo):
    producto = proyecto_completo.etapas[Etapa.PRODUCTO].artefacto
    producto["definiciones"] = [
        {"termino": "Bioequivalente de P", "definicion": "Mismo principio activo, concentración y forma; certificado."}
    ]
    texto = renderizar(proyecto_completo)["especificacion-producto.md"]
    seccion = texto[texto.index("## 8. Definiciones y reglas de negocio"):texto.index("## 9.")]
    assert "- **DEF-01 · Bioequivalente de P:** Mismo principio activo" in seccion  # T94: con su ID
    assert seccion.index("**Definiciones**") < seccion.index("**Reglas**") < seccion.index("RN-01")


def test_sin_definiciones_no_aparece_el_subtitulo(proyecto_completo):
    texto = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "## 8. Definiciones y reglas de negocio" in texto
    assert "**Definiciones**" not in texto


def test_casos_borde_con_donde_agregan_la_columna(proyecto_completo):
    producto = proyecto_completo.etapas[Etapa.PRODUCTO].artefacto
    sin = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "| Situación | Comportamiento esperado |\n" in sin
    producto["casos_borde"][0]["donde"] = "Al buscar"
    con = renderizar(proyecto_completo)["especificacion-producto.md"]
    assert "| Situación | Comportamiento esperado | Dónde |" in con
    assert "| Sin conexión | Mensaje y reintentar | Al buscar |" in con


def test_definiciones_vacias_solo_se_recomiendan(proyecto_completo):
    vacios = vacios_estructurales(proyecto_completo)
    assert any("definiciones" in v.descripcion and not v.requerido for v in vacios)


def test_los_prompts_piden_definiciones():
    assert '"definiciones"' in ETAPAS[Etapa.PRODUCTO]["guia"]
    assert '"donde"' in ETAPAS[Etapa.PRODUCTO]["guia"]
    assert "sin una definición exacta" in SISTEMA_PREPARACION
