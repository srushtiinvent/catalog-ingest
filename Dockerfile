# Stage 1: build the website
FROM node:20-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

# Stage 2: the Python app, which also serves the built website
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY catalog_ingest ./catalog_ingest
COPY fixtures ./fixtures
COPY sources.toml ./
COPY --from=web /web/dist ./web/dist
EXPOSE 8000
CMD ["sh", "-c", "python -m catalog_ingest serve --host 0.0.0.0 --port ${PORT:-8000}"]
