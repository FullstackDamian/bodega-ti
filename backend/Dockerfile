# ---- Etapa 1: build ----
FROM python:3.12-slim AS builder

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# ---- Etapa 2: runtime ----
FROM python:3.12-slim

# La aplicacion no corre como root
RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/home/appuser/.local/bin:$PATH

# El default de DEVOLUCION_IMAGES_DIR apunta a public/images del frontend, que
# existe en local pero no dentro del contenedor: el mkdir del lifespan fallaria
# con PermissionError (appuser solo posee /app) y la app no llegaria a arrancar.
# Se redirige a una ruta propia; en produccion montar un volumen o bucket aqui,
# porque es almacenamiento con estado y se pierde al recrear el contenedor.
ENV DEVOLUCION_IMAGES_DIR=/app/var/images

COPY --from=builder /root/.local /home/appuser/.local
COPY app ./app
COPY gunicorn_conf.py .

RUN mkdir -p /app/var/images && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

CMD ["gunicorn", "-c", "gunicorn_conf.py", "app.main:app"]
