# One container serves both the API and the built frontend.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/sample_data ./sample_data
COPY --from=web /web/dist /app/frontend/dist

RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser
# The database and the generated secret live in /data. Mount a volume there to keep them.
ENV DOPPEL_DB=/data/doppel.db
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
