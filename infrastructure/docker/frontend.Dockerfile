# syntax=docker/dockerfile:1.7
# Build the React/Vite app, then serve dist/ with unprivileged nginx (port 8080).
# Build from repo root:  docker build -f infrastructure/docker/frontend.Dockerfile -t siliconforge-frontend .

FROM node:20-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_API_URL=/api
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime
LABEL org.opencontainers.image.title="siliconforge-frontend"
# BACKEND_UPSTREAM is substituted into the template at container start by the
# nginx image's envsubst entrypoint (docker-compose: backend:8000).
ENV BACKEND_UPSTREAM=backend:8000 \
    NGINX_ENVSUBST_OUTPUT_DIR=/tmp/nginx-conf
COPY infrastructure/docker/nginx.conf /etc/nginx/nginx.conf
COPY infrastructure/docker/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
