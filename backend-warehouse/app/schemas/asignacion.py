"""Schemas del dominio de asignación: líder, cuadrilla, persona y asignación.

Todo el dominio vive en un archivo porque las cuatro entidades se usan siempre
juntas y ninguna tiene sentido por separado — separarlas obligaría a importar
cuatro módulos en cada router y cada service.

Nota sobre la agencia: no se guarda en ninguna de estas tablas. Se deriva por
`cuadrilla → lider → usuario.agencia_uuid`. Los repositorios la traen resuelta
en los Response para que las capas de arriba puedan aplicar el alcance sin
tener que volver a la BD.
"""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

# Tipos de asignación. Un único vocabulario para tres sitios: los `codigo` del catálogo
# tipo_asignacion (que alimenta el selector del formulario), los valores que
# admite ck_solicitud_detalle_tipo_asignacion, y estas constantes con las que
# ramifica el backend. Al ser el mismo, no pueden divergir.
TIPO_POR_TIEMPO = "por_tiempo"
TIPO_PERMANENTE = "permanente"
TIPOS_ASIGNACION = (TIPO_POR_TIEMPO, TIPO_PERMANENTE)

# Valores de solicitud_detalle.destino_equipo_reemplazado.
DESTINO_DEVOLVER = "devolver"
DESTINO_REASIGNAR = "reasignar"
DESTINOS_REEMPLAZO = (DESTINO_DEVOLVER, DESTINO_REASIGNAR)


def _texto_limpio(valor: str | None) -> str | None:
    """Cadena vacía → None. Evita filas con '' que luego se comportan distinto que NULL."""
    if valor is None:
        return None
    limpio = valor.strip()
    return limpio or None


# --------------------------------------------------------------------------
# Líder
# --------------------------------------------------------------------------
class LiderCreate(BaseModel):
    """Un líder nace con al menos una cuadrilla, y hay **dos formas** de dársela.

    `cuadrilla_nombre` crea una nueva. `cuadrilla_uuid` le traslada una que ya
    existe, que es lo normal cuando alguien entra a hacerse cargo de un equipo
    en marcha. Sin la segunda, el admin tenía que inventar una cuadrilla de
    relleno, traspasarle la buena y archivar la inventada: tres pasos para
    dejar basura en la base.

    Exactamente una de las dos, y solo al crear la ficha. Al reactivar sobran
    las dos: quien vuelve conserva las suyas, o se le traslada una después.
    """

    usuario_uuid: str
    cuadrilla_nombre: str | None = Field(default=None, min_length=1, max_length=120)
    cuadrilla_uuid: str | None = None

    @model_validator(mode="after")
    def _una_u_otra(self) -> "LiderCreate":
        if self.cuadrilla_nombre and self.cuadrilla_uuid:
            raise ValueError(
                "Elige una de las dos: crear una cuadrilla nueva o asignarle una "
                "existente. Las dos a la vez no."
            )
        return self


class LiderResponse(BaseModel):
    uuid: str
    usuario_uuid: str
    activo: bool
    # Resueltos por JOIN: quién es y de qué agencia, para no volver a consultar.
    usuario_nombre: str | None = None
    usuario_correo: str | None = None
    agencia_uuid: str | None = None
    agencia_codigo: str | None = None
    # Cuántas dirige, para mostrar. Calculado con COUNT, nunca guardado.
    cantidad_cuadrillas: int = 0
    # Cuántas puede usar de verdad: una archivada no admite gente. Este es el
    # que decide si al reactivarlo hay que darle una, para que no vuelva activo
    # pero congelado con su única cuadrilla archivada.
    cantidad_cuadrillas_activas: int = 0

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------
# Cuadrilla
# --------------------------------------------------------------------------
class CuadrillaCreate(BaseModel):
    lider_uuid: str
    nombre: str = Field(..., min_length=1, max_length=120)


class CuadrillaUpdate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=120)
    activa: bool
    # Sin lider_uuid a propósito: cambiar de líder es un traspaso, no una
    # edición. Si estuviera aquí, un líder podría apropiarse de la cuadrilla
    # de otro con un simple PUT.


class TraspasarCuadrillaRequest(BaseModel):
    """Absorción: otro líder pasa a dirigir esta cuadrilla.

    No mueve gente ni equipos. Los integrantes siguen en su cuadrilla y
    conservan lo que tienen; lo único que cambia es quién la dirige. El resto
    —alcance, avisos, quién responde ante bodega— se deriva de ahí.
    """

    lider_uuid: str


class CuadrillaResponse(BaseModel):
    uuid: str
    lider_uuid: str
    nombre: str
    activa: bool
    # Calculado con COUNT, nunca guardado: un contador en tabla se desincroniza
    # en cuanto alguien entra o sale de la cuadrilla.
    cantidad_integrantes: int = 0
    lider_nombre: str | None = None
    agencia_uuid: str | None = None

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------
# Persona (integrante) — ficha sin credenciales, no inicia sesión
# --------------------------------------------------------------------------
class PersonaCreate(BaseModel):
    cuadrilla_uuid: str
    nombre: str = Field(..., min_length=1, max_length=160)
    rut: str | None = Field(default=None, max_length=20)
    correo: str | None = Field(default=None, max_length=160)
    cargo: str | None = Field(default=None, max_length=120)

    @field_validator("rut", "correo", "cargo", mode="before")
    @classmethod
    def normalizar_create(cls, valor: str | None) -> str | None:
        return _texto_limpio(valor)


class PersonaUpdate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=160)
    rut: str | None = Field(default=None, max_length=20)
    correo: str | None = Field(default=None, max_length=160)
    cargo: str | None = Field(default=None, max_length=120)
    cuadrilla_uuid: str

    @field_validator("rut", "correo", "cargo", mode="before")
    @classmethod
    def normalizar_update(cls, valor: str | None) -> str | None:
        return _texto_limpio(valor)


class PersonaResponse(BaseModel):
    uuid: str
    cuadrilla_uuid: str
    nombre: str
    rut: str | None = None
    correo: str | None = None
    cargo: str | None = None
    activo: bool
    cuadrilla_nombre: str | None = None
    lider_uuid: str | None = None
    agencia_uuid: str | None = None
    # Cuántos equipos tiene en la mano ahora mismo. Lo necesita el flujo de
    # desvinculación: no se da de baja a alguien con equipos sin resolver.
    asignaciones_activas: int = 0
    # Su cuenta, si tiene. Un integrante puede no entrar nunca a la aplicación.
    usuario_uuid: str | None = None

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------
# Catálogo de tipos — alimenta el selector del formulario
# --------------------------------------------------------------------------
class TipoAsignacionResponse(BaseModel):
    uuid: str
    codigo: str
    nombre: str
    descripcion: str | None = None

    class Config:
        from_attributes = True


# --------------------------------------------------------------------------
# Asignación (el hecho)
# --------------------------------------------------------------------------
class AsignacionCreate(BaseModel):
    """Reparto de una línea de préstamo a un integrante.

    Ancla en la línea y no en el artículo: la línea ya trae el equipo, el líder,
    la agencia y las fechas, así que es imposible asignar algo que el líder no
    tenga en custodia.
    """

    solicitud_detalle_uuid: str
    persona_uuid: str
    descripcion: str | None = None
    # Sin modalidad: la trae la línea de préstamo. Repetirla aquí permitiría
    # que una asignación dijera «permanente» sobre una línea por tiempo.


class DesvincularPersonaRequest(BaseModel):
    """Petición de sacar a un integrante, diciendo qué pasa con lo que tiene.

    NO da de baja a nadie por sí sola: crea una petición que bodega evalúa.
    Sacar a alguien de una cuadrilla mueve equipos —a devolución o a otras
    manos— y bodega sigue cada uno de esos movimientos.

    El destino se declara al desvincular y no después: si el equipo quedara «en
    el aire» a nombre del líder, nadie tendría que decidir nunca dónde va, y esa
    es justo la situación que deja equipos perdidos.

    Los dos destinos son los mismos que los de una renovación, y se aplican por
    los mismos caminos: `devolver` deja la línea en devolución esperando a que
    bodega la reciba; `reasignar` abre la custodia a otro integrante sin que el
    equipo vuelva a bodega, porque nunca salió de la cuadrilla.
    """

    destino_equipos: str | None = None
    persona_receptora_uuid: str | None = None
    motivo: str | None = None

    @field_validator("destino_equipos")
    @classmethod
    def validar_destino(cls, valor: str | None) -> str | None:
        if valor is not None and valor not in DESTINOS_REEMPLAZO:
            raise ValueError(
                f"destino_equipos debe ser uno de {', '.join(DESTINOS_REEMPLAZO)}."
            )
        return valor

    @model_validator(mode="after")
    def receptor_solo_al_reasignar(self) -> "DesvincularPersonaRequest":
        """Espeja la regla de la renovación: reasignar exige destinatario.

        model_validator y no field_validator: los validadores de campo no corren
        sobre valores por defecto, así que omitir el receptor se colaría.
        """
        if self.destino_equipos == DESTINO_REASIGNAR and not self.persona_receptora_uuid:
            raise ValueError(
                "Al reasignar hay que indicar a qué integrante pasan los equipos."
            )
        if self.persona_receptora_uuid and self.destino_equipos != DESTINO_REASIGNAR:
            raise ValueError(
                "persona_receptora_uuid solo aplica con destino_equipos='reasignar'."
            )
        return self


class RetornoAsignacionRequest(BaseModel):
    """La persona devuelve el equipo al líder. No lo devuelve a bodega."""

    observaciones: str | None = None


# No hay Request de reasignación directa a propósito.
#
# Todo cambio de manos lo evalúa bodega. Mover un equipo de un integrante a otro
# no es una acción unilateral del líder: se pide como renovación y bodega la
# aprueba, igual que la primera entrega. Un endpoint de «reasignar» sin
# evaluación sería una puerta lateral que deja a bodega sin saber quién tiene qué.


class AsignacionResponse(BaseModel):
    uuid: str
    solicitud_detalle_uuid: str
    persona_uuid: str
    fecha_asignacion: datetime | None = None
    fecha_retorno_lider: datetime | None = None
    descripcion: str | None = None
    observaciones: str | None = None
    # Resueltos por JOIN para que la UI no tenga que encadenar llamadas.
    persona_nombre: str | None = None
    cuadrilla_uuid: str | None = None
    lider_uuid: str | None = None
    agencia_uuid: str | None = None
    articulo_uuid: str | None = None
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None
    tipo_asignacion: str | None = None

    # Ficha del equipo. Va aquí y no en una llamada aparte porque el líder abre
    # el detalle de varios integrantes seguidos: una petición por artículo
    # convertiría la pantalla en N+1. Todo opcional: son datos de catálogo que
    # un artículo puede no tener rellenos.
    articulo_numero_serie: str | None = None
    articulo_marca: str | None = None
    articulo_modelo: str | None = None
    # `anio` es una columna date en la tabla, no un entero.
    articulo_anio: date | None = None
    articulo_color: str | None = None
    # jsonb: el repositorio los entrega ya decodificados a dict.
    articulo_especificacion: dict[str, Any] = Field(default_factory=dict)
    articulo_condiciones: dict[str, Any] = Field(default_factory=dict)
    articulo_estado: str | None = None
    articulo_estado_color: str | None = None
    articulo_estado_texto_color: str | None = None
    categoria_nombre: str | None = None
    subcategoria_nombre: str | None = None
    # Accesorio de kit: se renueva y se devuelve con el equipo principal, nunca
    # por separado. Derivado de la relación del artículo, no guardado.
    es_accesorio_kit: bool = False

    # De dónde viene el equipo y hasta cuándo lo tiene.
    solicitud_referencia: str | None = None
    fecha_entrega: datetime | None = None
    # Null en permanentes: no vencen. Misma expresión que usa la cola de bodega.
    fecha_devolucion_efectiva: date | None = None

    # Los mismos dos que `ArticuloDelLiderResponse`, y por el mismo motivo: en
    # pantalla la ficha de equipo es UNA sola plantilla, la tenga un integrante
    # o el líder. Tenerlos solo en un lado hacía que los avisos que dependen de
    # ellos —«devolución pedida», «pasa a Fulano»— salieran en la mitad de las
    # tarjetas y en la otra no, sin dar ningún error.
    estado_linea: str | None = None
    traspaso_pendiente_a: str | None = None

    class Config:
        from_attributes = True

    @property
    def activa(self) -> bool:
        """Activa = sin fecha de retorno.

        No hay bandera ni estado guardado a propósito. La primera versión de
        este modelo tenía además una FK a un catálogo con «asignada/retornada»,
        y eso permitía que una fila dijera «retornada» sin fecha de retorno.
        Una sola fuente."""
        return self.fecha_retorno_lider is None


# --------------------------------------------------------------------------
# Renovación (el recibo)
# --------------------------------------------------------------------------
class RenovacionResponse(BaseModel):
    """Un equipo se cambió por otro. Hecho consumado, no estado.

    No existe `RenovacionCreate`: nadie crea un recibo a mano. Nace solo dentro
    de la transacción en que bodega confirma la entrega del equipo nuevo, que es
    el único momento en que la renovación de verdad ocurre.
    """

    uuid: str
    asignacion_anterior_uuid: str
    asignacion_nueva_uuid: str | None = None
    solicitud_detalle_uuid: str
    # De quién era el equipo que se cambió.
    persona_uuid: str
    persona_nombre: str | None = None
    articulo_anterior_uuid: str
    articulo_anterior_codigo: str | None = None
    articulo_anterior_nombre: str | None = None
    articulo_nuevo_uuid: str
    articulo_nuevo_codigo: str | None = None
    articulo_nuevo_nombre: str | None = None
    # Quién se quedó el equipo viejo. Nulo = volvió a bodega.
    destino_equipo_reemplazado: str
    persona_receptora_uuid: str | None = None
    persona_receptora_nombre: str | None = None
    fecha_renovacion: datetime
    bodeguero_uuid: str | None = None
    motivo: str | None = None
    # Resueltos por JOIN para el alcance y para enlazar con el expediente.
    solicitud_referencia: str | None = None
    agencia_uuid: str | None = None
    lider_uuid: str | None = None

    class Config:
        from_attributes = True

    @property
    def volvio_a_bodega(self) -> bool:
        return self.destino_equipo_reemplazado == DESTINO_DEVOLVER


# --------------------------------------------------------------------------
# Desvinculación (petición evaluada por bodega)
# --------------------------------------------------------------------------
ESTADO_DESV_PENDIENTE = "pendiente"
ESTADO_DESV_APROBADA = "aprobada"
ESTADO_DESV_RECHAZADA = "rechazada"
ESTADO_DESV_CANCELADA = "cancelada"
ESTADOS_DESVINCULACION = (
    ESTADO_DESV_PENDIENTE,
    ESTADO_DESV_APROBADA,
    ESTADO_DESV_RECHAZADA,
    ESTADO_DESV_CANCELADA,
)


class EvaluarDesvinculacionRequest(BaseModel):
    """Bodega aprueba o rechaza. Las observaciones son opcionales en los dos
    casos, pero son lo único que le explica al líder un rechazo."""

    observaciones: str | None = None

    @field_validator("observaciones", mode="before")
    @classmethod
    def limpiar(cls, valor: str | None) -> str | None:
        return _texto_limpio(valor)


class EquipoEnDesvinculacion(BaseModel):
    """Un equipo afectado por la petición, resuelto al leerla.

    Se calcula en cada lectura y no se guarda: entre que el líder la levanta y
    bodega la evalúa, los equipos de esa persona pueden cambiar. Guardar la
    lista congelaría una foto que dejaría de ser cierta.
    """

    asignacion_uuid: str
    articulo_uuid: str
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None
    es_accesorio_kit: bool = False


class DesvinculacionResponse(BaseModel):
    uuid: str
    persona_uuid: str
    persona_nombre: str | None = None
    lider_uuid: str
    lider_nombre: str | None = None
    cuadrilla_nombre: str | None = None
    agencia_uuid: str | None = None

    destino_equipos: str | None = None
    persona_receptora_uuid: str | None = None
    persona_receptora_nombre: str | None = None
    motivo: str | None = None

    estado: str
    fecha_solicitud: datetime
    fecha_evaluacion: datetime | None = None
    bodeguero_uuid: str | None = None
    bodeguero_nombre: str | None = None
    observaciones_bodega: str | None = None

    # Los equipos que tiene la persona AHORA. Vacío si no tiene ninguno.
    equipos: list[EquipoEnDesvinculacion] = []

    class Config:
        from_attributes = True

    @property
    def pendiente(self) -> bool:
        return self.estado == ESTADO_DESV_PENDIENTE


# --------------------------------------------------------------------------
# Reasignación (traspaso interno, lo evalúa bodega)
# --------------------------------------------------------------------------
class EvaluarReasignacionRequest(BaseModel):
    """Bodega resuelve un traspaso. El comentario llega al líder."""

    comentario: str | None = None


class ReasignacionResponse(BaseModel):
    """Petición de mover un equipo de un integrante a otro.

    Los tres estados se derivan de las fechas y no hay columna `estado`: la
    fecha ES el estado, igual que `asignacion.fecha_retorno_lider`. Una columna
    aparte permitiría una fila que dijera «aprobada» sin fecha de aprobación.
    """

    uuid: str
    solicitud_detalle_uuid: str
    persona_origen_uuid: str
    persona_destino_uuid: str
    asignacion_origen_uuid: str
    asignacion_destino_uuid: str | None = None
    motivo: str | None = None
    fecha_solicitud: datetime
    fecha_aprobacion: datetime | None = None
    fecha_rechazo: datetime | None = None
    bodeguero_uuid: str | None = None
    comentario_bodega: str | None = None
    # Resueltos por JOIN: bodega decide con nombres, no con uuids.
    persona_origen_nombre: str | None = None
    persona_destino_nombre: str | None = None
    persona_destino_cargo: str | None = None
    # Cuántos equipos tiene ya quien lo recibiría. Bodega decide con esto: si no
    # tiene nada el traspaso resuelve una necesidad; si ya tiene, lo probable es
    # que el equipo deba volver a bodega.
    persona_destino_equipos: int = 0
    articulo_uuid: str | None = None
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None
    articulo_numero_serie: str | None = None
    solicitud_referencia: str | None = None
    cuadrilla_nombre: str | None = None
    lider_uuid: str | None = None
    lider_nombre: str | None = None
    agencia_uuid: str | None = None
    solicitud_uuid: str | None = None
    # Accesorio de kit: se resuelve con el equipo principal, nunca por separado.
    es_accesorio_kit: bool = False

    class Config:
        from_attributes = True

    @property
    def pendiente(self) -> bool:
        return self.fecha_aprobacion is None and self.fecha_rechazo is None

    @property
    def estado(self) -> str:
        if self.fecha_aprobacion is not None:
            return "aprobada"
        if self.fecha_rechazo is not None:
            return "rechazada"
        return "pendiente"


class ArticuloDelLiderResponse(BaseModel):
    """Equipo en manos del líder, sin integrante que lo tenga.

    Los nombres de los campos del artículo son los MISMOS que en
    `AsignacionResponse` a propósito: la pantalla pinta la misma ficha venga de
    una custodia o del líder, y si divergieran habría que mantener dos plantillas
    diciendo lo mismo.

    No hereda de AsignacionResponse porque aquí no hay custodia: no existe
    `uuid` de asignación ni `persona_uuid`, y fingirlos sería inventar una fila
    que no está en la base.
    """

    # A quién espera pasar este equipo, si hay un traspaso sin resolver. None
    # en el caso normal. Sirve para que la pantalla lo diga: mientras esa
    # petición vive, el equipo está de paso por las manos del líder y no es
    # suyo para devolverlo.
    traspaso_pendiente_a: str | None = None

    # De qué integrante viene, si alguno lo tuvo antes. None si el líder lo
    # pidió para sí y nunca bajó al segundo escalón.
    #
    # No dice dónde está el equipo AHORA —eso el sistema no lo sabe hasta que
    # bodega lo recibe—, dice de dónde vino. Es lo único cierto, y es lo que el
    # líder necesita para saber a quién ir a buscarlo.
    venia_de: str | None = None

    solicitud_detalle_uuid: str
    solicitud_referencia: str | None = None
    agencia_uuid: str | None = None
    estado_linea: str | None = None
    tipo_asignacion: str | None = None
    fecha_entrega: datetime | None = None
    # Null en permanentes: no vencen.
    fecha_devolucion_efectiva: date | None = None

    articulo_uuid: str | None = None
    articulo_codigo: str | None = None
    articulo_nombre: str | None = None
    articulo_numero_serie: str | None = None
    articulo_marca: str | None = None
    articulo_modelo: str | None = None
    articulo_anio: date | None = None
    articulo_color: str | None = None
    articulo_especificacion: dict[str, Any] = Field(default_factory=dict)
    articulo_condiciones: dict[str, Any] = Field(default_factory=dict)
    articulo_estado: str | None = None
    articulo_estado_color: str | None = None
    articulo_estado_texto_color: str | None = None
    categoria_nombre: str | None = None
    subcategoria_nombre: str | None = None
    es_accesorio_kit: bool = False

    class Config:
        from_attributes = True
