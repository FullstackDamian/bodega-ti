from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.asignacion import (
    DESTINO_REASIGNAR,
    DESTINOS_REEMPLAZO,
    TIPO_POR_TIEMPO,
    TIPOS_ASIGNACION,
)


class LineaSolicitudCreate(BaseModel):
    """Una línea = un artículo pedido.

    El integrante y el tipo van aquí y no en la cabecera aunque el formulario
    los recoja una sola vez: bodega evalúa y entrega línea por línea, los kits
    se expanden a varias líneas, y la renovación reemplaza un equipo concreto.
    El formulario propaga el valor de la cabecera a cada línea al enviar.
    """

    subcategoria_uuid: str | None = None
    articulo_uuid: str

    # Para quién es. Nulo cuando quien pide no tiene cuadrilla (admin, bodeguero)
    # o pide para sí mismo. El service valida que sea de una cuadrilla suya.
    persona_uuid: str | None = None

    tipo_asignacion: str = TIPO_POR_TIEMPO

    # Renovación: qué viene a reemplazar esta línea y qué se hace con el equipo
    # viejo. La referencia y el destino van juntos o ninguno.
    #
    # `reemplaza_linea_uuid` es la forma CANÓNICA: una línea existe siempre,
    # tenga el equipo un integrante o el propio líder. `reemplaza_asignacion_uuid`
    # solo sirve cuando lo tiene un integrante, y se conserva por las líneas que
    # ya la usan — es deuda a retirar.
    reemplaza_linea_uuid: str | None = None
    reemplaza_asignacion_uuid: str | None = None
    destino_equipo_reemplazado: str | None = None
    # A quién pasa el equipo VIEJO cuando el destino es «reasignar».
    reasignar_a_persona_uuid: str | None = None

    @field_validator("tipo_asignacion")
    @classmethod
    def validar_tipo(cls, valor: str) -> str:
        if valor not in TIPOS_ASIGNACION:
            raise ValueError(
                f"tipo_asignacion debe ser uno de {', '.join(TIPOS_ASIGNACION)}."
            )
        return valor

    @field_validator("destino_equipo_reemplazado")
    @classmethod
    def validar_destino(cls, valor: str | None) -> str | None:
        if valor is not None and valor not in DESTINOS_REEMPLAZO:
            raise ValueError(
                f"destino_equipo_reemplazado debe ser uno de {', '.join(DESTINOS_REEMPLAZO)}."
            )
        return valor

    @model_validator(mode="after")
    def destino_solo_con_renovacion(self) -> "LineaSolicitudCreate":
        """Espeja ck_solicitud_detalle_destino_reemplazo: o van las dos o ninguna.

        Tiene que ser model_validator y no field_validator: los validadores de
        campo NO se ejecutan sobre valores por defecto, así que omitir
        `destino_equipo_reemplazado` se colaba sin validar.

        Se comprueba aquí además de en la base para devolver un 422 con mensaje
        legible en vez de dejar que reviente el constraint con un error de driver.
        """
        renueva = bool(self.reemplaza_linea_uuid or self.reemplaza_asignacion_uuid)
        if renueva and not self.destino_equipo_reemplazado:
            raise ValueError(
                "Al renovar hay que indicar destino_equipo_reemplazado "
                "('devolver' o 'reasignar')."
            )
        if self.destino_equipo_reemplazado and not renueva:
            raise ValueError(
                "destino_equipo_reemplazado solo aplica si se indica qué se "
                "reemplaza: reemplaza_linea_uuid."
            )
        # Espeja ck_solicitud_detalle_reasignar_destinatario. Sin el
        # destinatario, «reasignar» es una intención sin nadie al otro lado y
        # al entregar el equipo nuevo el viejo se quedaría sin dueño.
        es_reasignar = self.destino_equipo_reemplazado == DESTINO_REASIGNAR
        if es_reasignar and not self.reasignar_a_persona_uuid:
            raise ValueError(
                "Al reasignar hay que indicar a qué integrante pasa el equipo "
                "reemplazado."
            )
        if self.reasignar_a_persona_uuid and not es_reasignar:
            raise ValueError(
                "reasignar_a_persona_uuid solo aplica con "
                "destino_equipo_reemplazado='reasignar'."
            )
        return self


class SolicitudCreate(BaseModel):
    # Opcional: solo tiene sentido en préstamos por tiempo. Una asignación
    # permanente no tiene «hasta cuándo». El service la exige cuando alguna
    # línea es por_tiempo, que es donde la regla se puede evaluar.
    fecha_necesaria: date | None = None
    motivo: str | None = None
    departamento: str | None = None
    notas_adicionales: str | None = None
    articulos: list[LineaSolicitudCreate] = Field(min_length=1)


class LineaSolicitudResponse(BaseModel):
    uuid: str
    articulo_uuid: str
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None
    articulo_numero_serie: str | None = None
    estado_nombre: str
    fecha_evaluacion: datetime | None = None
    fecha_entrega: datetime | None = None
    fecha_devolucion_prevista: date | None = None
    fecha_devolucion_efectiva: date | None = None
    fecha_devolucion_real: datetime | None = None
    dias_prestamo: int = 0
    dias_prorroga: int = 0
    fecha_extension_solicitada: date | None = None
    motivo_extension: str | None = None
    motivo_devolucion: str | None = None
    comentarios_devolucion: str | None = None
    vencida: bool = False
    bodeguero_uuid: str | None = None


class SolicitudResponse(BaseModel):
    uuid: str
    referencia: str
    usuario_uuid: str
    usuario_nombre: str | None = None
    agencia_uuid: str
    fecha_solicitud: datetime
    fecha_necesaria: date | None = None
    motivo: str | None = None
    departamento: str | None = None
    notas_adicionales: str | None = None
    lineas: list[LineaSolicitudResponse] = []


class EntregarLineaRequest(BaseModel):
    """Entrega física al líder.

    La fecha es opcional en el contrato pero NO opcional en la práctica: el
    service la exige en las líneas `por_tiempo` y la prohíbe en las permanentes.
    Se decide allí y no aquí porque el tipo vive en la línea que ya está en BD,
    y el payload no lo trae.
    """

    fecha_devolucion_prevista: date | None = None


class ProrrogarLineaRequest(BaseModel):
    """Petición de prórroga (colaborador). Bodega confirma después."""

    fecha_extension_solicitada: date
    motivo_extension: str | None = None


class DevolverLineaRequest(BaseModel):
    """Pedido de devolución. Motivo obligatorio; fotos opcionales en storage local."""

    imagenes: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Fotos opcionales del equipo en data URL (base64). Máximo 5.",
    )
    motivo: str = Field(min_length=1, description="Motivo de la devolución.")
    comentarios: str | None = None

    @field_validator("imagenes")
    @classmethod
    def _imagenes_no_vacias(cls, value: list[str]) -> list[str]:
        if any(not img.strip() for img in value):
            raise ValueError("Las imágenes no pueden ser cadenas vacías.")
        return value

    @field_validator("motivo")
    @classmethod
    def _motivo_no_vacio(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("El motivo de devolución es obligatorio.")
        return text

    @field_validator("comentarios")
    @classmethod
    def _comentarios_trim(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class MovimientoRecienteResponse(BaseModel):
    uuid: str
    solicitud_uuid: str
    referencia: str
    articulo_codigo: str
    articulo_nombre: str
    articulo_numero_serie: str | None = None
    usuario_nombre: str
    estado_nombre: str
    fecha_movimiento: datetime
    fecha_solicitud: datetime | None = None
    fecha_evaluacion: datetime | None = None
    fecha_entrega: datetime | None = None
    fecha_devolucion_real: datetime | None = None

    class Config:
        from_attributes = True


class ResumenSolicitudesResponse(BaseModel):
    """KPIs de movimientos por agencia (conteo de líneas en solicitud_detalle)."""

    # «activas» cuenta solo préstamos por tiempo: son los que bodega tiene que
    # vigilar. Las permanentes van aparte porque solo crecen y nunca vencen;
    # mezclarlas enterraría los pocos atrasos reales entre cientos de equipos
    # que están donde deben estar.
    activas: int
    por_vencer: int
    vencidas: int
    devueltas: int
    permanentes_activas: int = 0


class LineaColaResponse(BaseModel):
    """Vista plana para cola de bodeguero / mis movimientos."""

    linea_uuid: str
    solicitud_uuid: str
    referencia: str
    usuario_uuid: str
    usuario_nombre: str
    usuario_correo: str
    agencia_uuid: str
    fecha_solicitud: datetime
    # Nula en asignaciones permanentes. Este es el schema que alimenta «Mis
    # movimientos» y la cola de bodega: si exige fecha, una sola permanente
    # hace fallar la lista entera y las dos pantallas se ven vacías.
    fecha_necesaria: date | None = None
    motivo: str | None = None
    departamento: str | None = None
    notas_adicionales: str | None = None
    articulo_uuid: str
    articulo_codigo: str
    articulo_nombre: str
    articulo_numero_serie: str | None = None
    estado_nombre: str
    fecha_evaluacion: datetime | None = None
    fecha_entrega: datetime | None = None
    fecha_devolucion_prevista: date | None = None
    fecha_devolucion_efectiva: date | None = None
    fecha_devolucion_real: datetime | None = None
    dias_prestamo: int = 0
    dias_prorroga: int = 0
    fecha_extension_solicitada: date | None = None
    motivo_extension: str | None = None
    motivo_devolucion: str | None = None
    comentarios_devolucion: str | None = None
    vencida: bool = False
    # Modalidad y destinatario. Van en la lista porque son lo primero que
    # bodega necesita saber para evaluar: una permanente no tiene plazo que
    # controlar, y el equipo termina en manos del integrante, no del líder.
    tipo_asignacion: str = TIPO_POR_TIEMPO
    persona_uuid: str | None = None
    persona_nombre: str | None = None

    # Renovación. Bodega evalúa esta línea igual que cualquier otra, pero
    # necesita saber que al entregarla entra OTRO equipo a su cola de
    # recepción —o cambia de manos dentro de la cuadrilla—. No es un estado
    # del catálogo: la línea sigue siendo pendiente → aprobada → entregada.
    # Quién tiene el equipo AHORA. Distinto de `persona_nombre`, que dice para
    # quién se pidió y no cambia nunca. None = lo tiene el líder, o aún no ha
    # salido de bodega.
    poseedor_nombre: str | None = None
    reemplaza_asignacion_uuid: str | None = None
    # La referencia CANÓNICA. Viaja hasta bodega porque su pantalla decide con
    # ella si la línea es una renovación; mirando solo la de custodia, las del
    # líder —que nunca la tienen— se le presentaban como solicitudes normales.
    reemplaza_linea_uuid: str | None = None
    destino_equipo_reemplazado: str | None = None
    reasignar_a_persona_uuid: str | None = None
    reasignar_a_persona_nombre: str | None = None
    # De quién y qué equipo se renueva, resueltos por JOIN.
    # `renueva_persona_nombre` va a None cuando el equipo lo tenía el LÍDER: no
    # es un dato que falte, es que no había integrante que lo tuviera.
    renueva_persona_nombre: str | None = None
    renueva_articulo_codigo: str | None = None
    renueva_articulo_nombre: str | None = None

    @property
    def es_renovacion(self) -> bool:
        """Cualquiera de las dos referencias basta. Una línea siempre existe;
        la custodia solo cuando el equipo lo tiene un integrante."""
        return (
            self.reemplaza_linea_uuid is not None
            or self.reemplaza_asignacion_uuid is not None
        )
    # Accesorio de kit: aprobar/rechazar solo desde el padre.
    es_accesorio_kit: bool = False
    # S/N del equipo padre (solo si es_accesorio_kit).
    kit_padre_numero_serie: str | None = None
    # Fotos de devolución existentes en disco (rutas públicas /images/...).
    imagenes_devolucion: list[str] = []


AccionEvaluacion = Literal["aprobar", "rechazar"]
