# Imagen del frontend: se compila con Node y se sirve con nginx.
#   docker build -t ideator-frontend --build-arg VITE_API_URL=http://localhost:8000 frontend
#
# VITE_API_URL se incrusta en el código al compilar: si cambia la URL del backend,
# hay que reconstruir la imagen (docker compose build frontend).

# 1. Compilación
FROM node:22-alpine AS construccion
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

# 2. Servidor estático
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=construccion /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s CMD wget -q -O /dev/null http://localhost/ || exit 1
