"""Generación y descarga de los documentos Markdown, y catálogo de arquitecturas base.

Desde T96 son tres: especificacion-producto.md, arquitectura.md y pruebas.md. Una exportación anterior a
la migración 0007 no tiene pruebas.md y se sigue descargando con los dos que tenía.
"""

from __future__ import annotations

import io
import uuid
import zipfile

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from ideator.catalogo import arquitecturas_base
from ideator.esquemas.comunes import Etapa as EtapaIA
from ideator.esquemas.proyecto import slug
from ideator.exportar import renderizar
from ideator.orquestador import Orquestador
from ideator.preparacion import cerrar_con_supuestos, problemas_para_generar
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.dependencias import usuario_actual
from app.errores import ErrorApi
from app.esquemas.ideator import ExportacionEntrada, ExportacionSalida
from app.modelos import Usuario
from app.modelos_ideator import Exportacion
from app.permisos import Acceso, Rol, parsear_id, requerir_rol
from app.rutas.ideator import contexto_ia
from app.servicios import estado_ideator, requisitos
from app.servicios.estado_ideator import ContextoIA

router = APIRouter(tags=["documentos"])

ESPECIFICACION = "especificacion-producto.md"
ARQUITECTURA = "arquitectura.md"
PRUEBAS = "pruebas.md"
ARCHIVOS = (ESPECIFICACION, ARQUITECTURA, PRUEBAS)


def _contenidos(exportacion: Exportacion) -> dict[str, str]:
    """Los documentos de una exportación, en orden. Las anteriores a T96 no traen pruebas.md."""
    contenidos = {ESPECIFICACION: exportacion.especificacion_md, ARQUITECTURA: exportacion.arquitectura_md}
    if exportacion.pruebas_md is not None:
        contenidos[PRUEBAS] = exportacion.pruebas_md
    return contenidos


def _salida(exportacion: Exportacion, generado_por: str | None) -> ExportacionSalida:
    return ExportacionSalida(
        id=exportacion.id, version_contenido=exportacion.version_contenido, generado_por=generado_por,
        creado_en=exportacion.creado_en, archivos=list(_contenidos(exportacion)),
    )


@router.post(
    "/proyectos/{proyecto_id}/exportaciones", status_code=201, response_model=ExportacionSalida,
    summary="Generar los tres .md (409 con la lista de pendientes si el proyecto no está listo)",
)
def generar(
    datos: ExportacionEntrada | None = None,
    acceso: Acceso = Depends(requerir_rol(Rol.EDITOR)),
    db: Session = Depends(obtener_sesion),
    contexto: ContextoIA = Depends(contexto_ia),
):
    forzar = bool(datos and datos.forzar)
    nueva_id = uuid.uuid4()

    def operacion(orq: Orquestador) -> Exportacion:
        ia = orq.proyecto
        # Los pendientes que el owner marcó a mano como cumplidos no impiden generar.
        problemas = problemas_para_generar(ia, forzar=forzar, aceptados=requisitos.aceptados(db, acceso.proyecto.id))
        if problemas:
            raise ErrorApi(409, "NO_LISTO_PARA_GENERAR", "Todavía no se pueden generar los documentos.", problemas)
        # T87: las preguntas de la Revisión que quedaron sin responder (y no bloquean) pasan a supuestos.
        cerrar_con_supuestos(ia)
        documentos = renderizar(ia)
        exportacion = Exportacion(
            id=nueva_id, proyecto_id=acceso.proyecto.id, generado_por=acceso.usuario.id,
            version_contenido=ia.version_global,
            especificacion_md=documentos[ESPECIFICACION], arquitectura_md=documentos[ARQUITECTURA],
            pruebas_md=documentos[PRUEBAS],
        )
        db.add(exportacion)  # se confirma junto con el resto de la operación
        ia.registrar("documentos_generados", f"Exportación {nueva_id} (versión {ia.version_global})", EtapaIA.REVISION)
        return exportacion

    exportacion = estado_ideator.ejecutar(db, acceso.proyecto, acceso.usuario, contexto, operacion)
    return _salida(db.get(Exportacion, exportacion.id), acceso.usuario.nombre)


@router.get("/proyectos/{proyecto_id}/exportaciones", response_model=list[ExportacionSalida], summary="Documentos generados (más reciente primero)")
def listar(acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)), db: Session = Depends(obtener_sesion)):
    filas = db.execute(
        select(Exportacion, Usuario.nombre)
        .outerjoin(Usuario, Usuario.id == Exportacion.generado_por)
        .where(Exportacion.proyecto_id == acceso.proyecto.id)
        .order_by(Exportacion.creado_en.desc())
    ).all()
    return [_salida(e, nombre) for e, nombre in filas]


def _exportacion(db: Session, acceso: Acceso, exportacion_id: str) -> Exportacion:
    mensaje = "La exportación no existe."
    exportacion = db.get(Exportacion, parsear_id(exportacion_id, "EXPORTACION_NO_ENCONTRADA", mensaje))
    if exportacion is None or exportacion.proyecto_id != acceso.proyecto.id:
        raise ErrorApi(404, "EXPORTACION_NO_ENCONTRADA", mensaje)
    return exportacion


@router.get("/proyectos/{proyecto_id}/exportaciones/{exportacion_id}/archivos/{nombre}", summary="Descargar un .md")
def descargar_archivo(
    exportacion_id: str,
    nombre: str,
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    exportacion = _exportacion(db, acceso, exportacion_id)
    contenidos = _contenidos(exportacion)
    if nombre not in contenidos:
        raise ErrorApi(404, "ARCHIVO_NO_ENCONTRADO", f"Archivos disponibles: {', '.join(contenidos)}.")
    contenido = contenidos[nombre]
    return Response(
        contenido, media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get("/proyectos/{proyecto_id}/exportaciones/{exportacion_id}/zip", summary="Descargar los .md en un zip")
def descargar_zip(
    exportacion_id: str,
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    exportacion = _exportacion(db, acceso, exportacion_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archivo:
        for nombre_archivo, contenido in _contenidos(exportacion).items():
            archivo.writestr(nombre_archivo, contenido)
    nombre = f"{slug(acceso.proyecto.nombre)}-thinkit.zip"
    return Response(
        buffer.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get(
    "/proyectos/{proyecto_id}/vista-previa/{nombre}",
    summary="Vista previa de un .md con el estado actual, sin generar ni guardar nada (T80)",
)
def vista_previa(
    nombre: str,
    acceso: Acceso = Depends(requerir_rol(Rol.VIEWER)),
    db: Session = Depends(obtener_sesion),
):
    """Arma el documento tal como saldría ahora, para revisarlo antes de generar.

    No toma el bloqueo del proyecto ni crea una exportación: es solo lectura. Funciona aunque falten
    etapas o datos; lo que falta se ve vacío en el documento y aparece en «Antes de generar».
    """
    if nombre not in ARCHIVOS:
        raise ErrorApi(404, "ARCHIVO_NO_ENCONTRADO", f"Archivos disponibles: {', '.join(ARCHIVOS)}.")
    ia, _ = estado_ideator.leer(db, acceso.proyecto)
    contenido = renderizar(ia)[nombre]
    return Response(contenido, media_type="text/markdown; charset=utf-8", headers={"Cache-Control": "no-store"})


@router.get("/arquitecturas-base", summary="Catálogo de las cinco arquitecturas base")
def catalogo(_: Usuario = Depends(usuario_actual)) -> list[dict]:
    return arquitecturas_base()
