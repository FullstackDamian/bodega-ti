"""Configuración de Gunicorn.

Un solo worker Uvicorn: en un entorno de 1 vCPU (típico de un contenedor
pequeño en Cloud Run / App Service), más workers no agregan capacidad real
— solo generan contención de CPU y multiplican las conexiones abiertas
hacia el pool de Postgres sin beneficio. La concurrencia real la da asyncio
dentro de ese único worker, no procesos adicionales.

Si el servicio se escala a más vCPUs, subir workers en proporción
(regla general: workers = vCPUs), no antes.
"""

bind = "0.0.0.0:8080"
worker_class = "uvicorn.workers.UvicornWorker"
workers = 1
timeout = 60  # debe calzar con el timeout del servicio en la nube donde se despliegue
keepalive = 5
