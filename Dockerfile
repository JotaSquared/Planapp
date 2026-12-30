FROM node:24-bookworm-slim AS ui
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit
COPY frontend/ ./
RUN npm run build
FROM python:3.12-slim
WORKDIR /srv
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=ui /web/dist ./static
USER 10001
CMD ["python", "-m", "app.start"]
