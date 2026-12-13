"""Lo que la campana necesita para pintar un aviso.

No lleva el texto: lleva el `tipo` y los datos con los que la pantalla compone
la frase. La razón está en el repositorio — guardar la redacción congelaría el
vocabulario del día en que se escribió la fila.
"""

from datetime import datetime

from pydantic import BaseModel


class NotificacionResponse(BaseModel):
    uuid: str
    # 'aprobacion' | 'rechazo' | 'recordatorio_devolucion' | 'vencimiento'
    tipo: str
    fecha_envio: datetime
    # None = sin leer. Es lo que cuenta la burbuja.
    fecha_leida: datetime | None = None

    # A qué se refiere. Con esto la pantalla arma el texto y el enlace.
    solicitud_detalle_uuid: str
    solicitud_uuid: str
    referencia: str | None = None
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None

    # Dónde está la línea AHORA. El aviso dice lo que pasó; esto dice si sigue
    # siendo actual —un «aprobado» sobre una línea ya entregada es historia—.
    estado_actual: str | None = None

    class Config:
        from_attributes = True


class ResumenNotificaciones(BaseModel):
    """La carga de una sola llamada: la lista y el número de la burbuja."""

    sin_leer: int
    items: list[NotificacionResponse]
