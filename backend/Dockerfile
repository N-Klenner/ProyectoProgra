# Imagen de la API. Se construye desde la raíz del repositorio:
#   docker build -f backend/Dockerfile .
# (el contexto es la raíz para poder incluir el núcleo de IA, ideator-ia/)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 1. Núcleo de IA (con el cliente de Claude, para poder cambiar de proveedor sin reconstruir)
WORKDIR /srv/ideator-ia
COPY ideator-ia/pyproject.toml ideator-ia/README.md ./
COPY ideator-ia/ideator ./ideator
RUN pip install ".[claude]"

# 2. Backend
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/README.md ./
COPY backend/app ./app
RUN pip install .

COPY backend/alembic.ini ./
COPY backend/alembic ./alembic

RUN useradd --create-home --uid 10001 ideator
USER ideator

# T140: el puerto sale de PORT. Google Cloud Run la define (8080); en Docker Compose no existe y queda 8000.
# Al arrancar se aplican las migraciones pendientes (alembic upgrade head): en Cloud Run, si fallan (por
# ejemplo, sin conexión a Cloud SQL), la versión nueva no se publica y sigue atendiendo la anterior.
# FORWARDED_ALLOW_IPS (uvicorn): en Cloud Run vale "*" porque la conexión llega desde el balanceador de Google.
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\", \"8000\")}/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:crear_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers"]
