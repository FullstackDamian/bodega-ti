from pydantic import BaseModel, Field


class AgenciaConfigUpdate(BaseModel):
    plazo_maximo_dias: int = Field(..., ge=1, le=365)
    alerta_vencimiento_dias: int = Field(..., ge=0, le=90)
    max_equipos_por_solicitud: int = Field(..., ge=1, le=20)
    notificar_confirmacion_mail: bool


class AgenciaConfigResponse(AgenciaConfigUpdate):
    agencia_uuid: str

    class Config:
        from_attributes = True


def config_defaults(agencia_uuid: str) -> AgenciaConfigResponse:
    return AgenciaConfigResponse(
        agencia_uuid=agencia_uuid,
        plazo_maximo_dias=30,
        alerta_vencimiento_dias=7,
        max_equipos_por_solicitud=3,
        notificar_confirmacion_mail=True,
    )
