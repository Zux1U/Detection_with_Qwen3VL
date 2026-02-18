"""
Настройки детекции через API
"""
from dataclasses import dataclass, asdict, field
from typing import Optional, List
import json
from pathlib import Path


@dataclass
class DetectionSettings:
    """Настройки детекции - что искать и как"""
    
    # Промпт для VLM - что детектить
    # Пользователь может написать: "человек с поднятыми руками", "человек лежит", etc.
    detection_prompt: str = "Locate all persons and describe their pose and actions"
    
    # Интервал анализа (секунды между запросами к VLM)
    analysis_interval: float = 3.0
    
    # Порог движения (0.01 = 1% пикселей изменились)
    motion_threshold: float = 0.01
    
    # Минимальная уверенность для отображения bbox (0-1)
    min_confidence: float = 0.5
    
    # Качество JPEG для VLM (1-100, выше = лучше качество но больше размер)
    jpeg_quality: int = 95
    
    # Цвета для разных уровней угроз
    threat_colors: dict = field(default_factory=lambda: {
        "critical": "#ff0000",  # Красный
        "high": "#ff8800",      # Оранжевый
        "low": "#ffcc00",       # Желтый
        "none": "#00ff00"       # Зеленый
    })
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data):
        return cls(**data)
    
    def save(self, path: str = "settings.json"):
        with open(path, 'w') as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
    
    @classmethod
    def load(cls, path: str = "settings.json"):
        if not Path(path).exists():
            settings = cls()
            settings.save(path)
            return settings
        with open(path, encoding='utf-8') as f:
            return cls.from_dict(json.load(f))


# Глобальные настройки
_settings = DetectionSettings.load()


def get_settings() -> DetectionSettings:
    """Получить текущие настройки"""
    return _settings


def update_settings(**kwargs) -> DetectionSettings:
    """Обновить настройки"""
    global _settings
    for key, value in kwargs.items():
        if hasattr(_settings, key):
            setattr(_settings, key, value)
    _settings.save()
    return _settings


def get_vlm_prompt() -> str:
    """Получить промпт для VLM с инструкциями по bbox"""
    base_prompt = _settings.detection_prompt
    print(f"[Settings] Используется промпт: {base_prompt[:60]}...")
    
    return f"""{base_prompt}

Analyze the image carefully and return results in this exact JSON format:
{{
  "detections": [
    {{
      "object_bbox": [x1, y1, x2, y2],  // Normalized coordinates 0-1
      "label": "description",            // What is detected
      "confidence": 0.95,                // Detection confidence 0-1
      "threat_level": "none",           // critical/high/low/none
      "reasoning": "explanation"        // Brief explanation
    }}
  ]
}}

Important:
- Coordinates must be in format [x1, y1, x2, y2] where x1<x2 and y1<y2
- All coordinates normalized to 0-1 range
- If nothing matches the query, return empty array: {{"detections": []}}"""
