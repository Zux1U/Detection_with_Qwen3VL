"""
Протокол коммуникации между Inference Node и Web Node
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Tuple
from enum import Enum
from datetime import datetime
import json


class ThreatLevel(Enum):
    """Уровни угрозы"""
    CRITICAL = "critical"
    HIGH = "high"
    LOW = "low"
    NONE = "none"


class WeaponClass(Enum):
    """Классы оружия"""
    FIREARM = "firearm"
    COLD_WEAPON = "cold_weapon"
    TOOL = "tool"
    UNKNOWN = "unknown"


class GripType(Enum):
    """Типы хвата"""
    COMBAT_GRIP = "combat_grip"
    CASUAL_GRIP = "casual_grip"
    UTILITY_GRIP = "utility_grip"
    CONCEALED = "concealed"


class Hand(Enum):
    """Рука"""
    LEFT = "left"
    RIGHT = "right"
    BOTH = "both"


@dataclass
class Detection:
    """Результат детекции объекта"""
    object_bbox: List[float]  # [x1, y1, x2, y2] нормализованные 0-1000 или 0-1
    hand_contact_bbox: Optional[List[float]] = None
    weapon_class: WeaponClass = WeaponClass.UNKNOWN
    grip_type: Optional[GripType] = None
    hand: Optional[Hand] = None
    threat_level: ThreatLevel = ThreatLevel.NONE
    confidence: float = 0.0
    reasoning: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "object_bbox": self.object_bbox,
            "hand_contact_bbox": self.hand_contact_bbox,
            "weapon_class": self.weapon_class.value,
            "grip_type": self.grip_type.value if self.grip_type else None,
            "hand": self.hand.value if self.hand else None,
            "threat_level": self.threat_level.value,
            "confidence": self.confidence,
            "reasoning": self.reasoning
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Detection':
        return cls(
            object_bbox=data["object_bbox"],
            hand_contact_bbox=data.get("hand_contact_bbox"),
            weapon_class=WeaponClass(data.get("weapon_class", "unknown")),
            grip_type=GripType(data["grip_type"]) if data.get("grip_type") else None,
            hand=Hand(data["hand"]) if data.get("hand") else None,
            threat_level=ThreatLevel(data.get("threat_level", "none")),
            confidence=data.get("confidence", 0.0),
            reasoning=data.get("reasoning", "")
        )


@dataclass
class FrameAnalysis:
    """Результат анализа кадра"""
    frame_timestamp: str
    camera_id: str
    detections: List[Detection]
    processing_time_ms: float
    inference_node_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame_timestamp": self.frame_timestamp,
            "camera_id": self.camera_id,
            "detections": [d.to_dict() for d in self.detections],
            "processing_time_ms": self.processing_time_ms,
            "inference_node_id": self.inference_node_id
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'FrameAnalysis':
        return cls(
            frame_timestamp=data["frame_timestamp"],
            camera_id=data["camera_id"],
            detections=[Detection.from_dict(d) for d in data.get("detections", [])],
            processing_time_ms=data.get("processing_time_ms", 0.0),
            inference_node_id=data.get("inference_node_id", "")
        )


@dataclass
class KeyframeRequest:
    """Запрос на анализ ключевого кадра"""
    camera_id: str
    timestamp: str
    image_base64: str
    previous_context: List[Dict[str, Any]] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "camera_id": self.camera_id,
            "timestamp": self.timestamp,
            "image_base64": self.image_base64,
            "previous_context": self.previous_context
        }


@dataclass
class QueryRequest:
    """Запрос на интерактивный вопрос к модели"""
    camera_id: str
    timestamp: str
    query: str
    crop_base64: str
    click_coordinates: Optional[Tuple[int, int]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "camera_id": self.camera_id,
            "timestamp": self.timestamp,
            "query": self.query,
            "crop_base64": self.crop_base64,
            "click_coordinates": self.click_coordinates
        }


@dataclass
class QueryResponse:
    """Ответ на интерактивный запрос"""
    query: str
    response: str
    processing_time_ms: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "response": self.response,
            "processing_time_ms": self.processing_time_ms
        }


# WebSocket сообщения
class MessageType(Enum):
    """Типы WebSocket сообщений"""
    # Web Node -> Inference Node
    KEYFRAME_FOR_ANALYSIS = "keyframe_for_analysis"
    QUERY_REQUEST = "query_request"
    PING = "ping"
    
    # Inference Node -> Web Node
    ANALYSIS_RESULT = "analysis_result"
    QUERY_RESPONSE = "query_response"
    PONG = "pong"
    ERROR = "error"
    STATUS = "status"


@dataclass
class WebSocketMessage:
    """WebSocket сообщение"""
    msg_type: MessageType
    payload: Dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    
    def to_json(self) -> str:
        return json.dumps({
            "type": self.msg_type.value,
            "payload": self.payload,
            "timestamp": self.timestamp
        })
    
    @classmethod
    def from_json(cls, json_str: str) -> 'WebSocketMessage':
        data = json.loads(json_str)
        return cls(
            msg_type=MessageType(data["type"]),
            payload=data.get("payload", {}),
            timestamp=data.get("timestamp", datetime.utcnow().isoformat())
        )
