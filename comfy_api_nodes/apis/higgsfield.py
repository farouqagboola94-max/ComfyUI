from enum import Enum
from typing import List, Optional

from pydantic import BaseModel


class HiggsfieldImageModel(str, Enum):
    SOUL_2 = "soul_2"
    RECRAFT_V4_1 = "recraft_v4_1"
    SOUL_LOCATION = "soul_location"
    NANO_BANANA_PRO = "nano_banana_pro"


class HiggsfieldVideoModel(str, Enum):
    KLING_3_0 = "kling3_0"
    KLING_3_0_TURBO = "kling3_0_turbo"
    SEEDANCE_2_0 = "seedance_2_0"


class HiggsfieldImageParams(BaseModel):
    aspect_ratio: Optional[str] = "1:1"
    count: int = 1


class HiggsfieldVideoParams(BaseModel):
    aspect_ratio: Optional[str] = "16:9"
    duration: Optional[int] = 5


class HiggsfieldMediaInput(BaseModel):
    role: str
    value: str


class HiggsfieldImageGenerationRequest(BaseModel):
    model: str
    prompt: str
    params: Optional[HiggsfieldImageParams] = None


class HiggsfieldVideoGenerationRequest(BaseModel):
    model: str
    prompt: str
    params: Optional[HiggsfieldVideoParams] = None
    medias: Optional[List[HiggsfieldMediaInput]] = None


class HiggsfieldJobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    ERROR = "error"


class HiggsfieldOutputMedia(BaseModel):
    id: Optional[str] = None
    url: Optional[str] = None
    type: Optional[str] = None


class HiggsfieldGenerationResponse(BaseModel):
    id: str
    status: str
    outputs: Optional[List[HiggsfieldOutputMedia]] = None
    medias: Optional[List[HiggsfieldOutputMedia]] = None
    error: Optional[str] = None
