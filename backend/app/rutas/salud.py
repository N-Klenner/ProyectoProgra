"""Health check del servicio y de la base de datos."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import obtener_sesion

router = APIRouter(tags=["salud"])


@router.get("/health", summary="Estado del servicio")
def salud(db: Session = Depends(obtener_sesion)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"estado": "degradado", "base_datos": "error"}, status_code=503)
    return {"estado": "ok", "base_datos": "ok"}
