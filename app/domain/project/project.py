from datetime import datetime, timezone
from pydantic import BaseModel, Field

class AceClipProject(BaseModel):
    format_name: str = "AceClip"
    format_version: int = 1
    project_id: str
    name: str = "Novo Projeto"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    modified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    frame_rate: float = 30.0
    width: int = 1920
    height: int = 1080
    media: list[dict] = Field(default_factory=list)
    tracks: list[dict] = Field(default_factory=list)
    markers: list[dict] = Field(default_factory=list)
