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

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:crear_app --factory --host 0.0.0.0 --port 8000 --proxy-headers"]
