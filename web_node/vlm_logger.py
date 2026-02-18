"""
Логгер для VLM запросов и ответов
"""
from datetime import datetime
from typing import List, Dict
from dataclasses import dataclass, asdict
import json
from pathlib import Path


@dataclass
class VLMLogEntry:
    """Запись лога VLM"""
    timestamp: str
    prompt: str
    raw_response: str
    detections_count: int
    processing_time_ms: float
    
    def to_dict(self):
        return {
            "timestamp": self.timestamp,
            "prompt": self.prompt[:200] + "..." if len(self.prompt) > 200 else self.prompt,
            "raw_response": self.raw_response[:500] + "..." if len(self.raw_response) > 500 else self.raw_response,
            "detections_count": self.detections_count,
            "processing_time_ms": self.processing_time_ms
        }


class VLMLogger:
    """Логгер для VLM"""
    
    def __init__(self, max_entries: int = 100):
        self.max_entries = max_entries
        self.logs: List[VLMLogEntry] = []
        self._current_prompt: str = ""
        self._current_response: str = ""
    
    def log_prompt(self, prompt: str):
        """Логирование промпта"""
        self._current_prompt = prompt
    
    def log_response(self, response: str):
        """Логирование ответа"""
        self._current_response = response
    
    def log_complete(self, detections_count: int, processing_time_ms: float):
        """Логирование завершения"""
        entry = VLMLogEntry(
            timestamp=datetime.now().isoformat(),
            prompt=self._current_prompt,
            raw_response=self._current_response,
            detections_count=detections_count,
            processing_time_ms=processing_time_ms
        )
        self.logs.insert(0, entry)  # Новые сверху
        
        # Ограничиваем размер
        if len(self.logs) > self.max_entries:
            self.logs = self.logs[:self.max_entries]
        
        # Сохраняем в файл
        self._save_to_file(entry)
    
    def _save_to_file(self, entry: VLMLogEntry):
        """Сохранить лог в файл"""
        log_file = Path("vlm_logs.txt")
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"\n{'='*80}\n")
            f.write(f"[{entry.timestamp}] VLM Request/Response\n")
            f.write(f"{'='*80}\n")
            f.write(f"PROMPT:\n{entry.prompt}\n\n")
            f.write(f"RESPONSE:\n{entry.raw_response}\n\n")
            f.write(f"RESULT: {entry.detections_count} objects, {entry.processing_time_ms:.1f}ms\n")
            f.write(f"{'='*80}\n")
    
    def get_logs(self, limit: int = 20) -> List[Dict]:
        """Получить последние логи"""
        return [log.to_dict() for log in self.logs[:limit]]
    
    def get_latest(self) -> Dict:
        """Получить последний лог"""
        if self.logs:
            return self.logs[0].to_dict()
        return {}


# Глобальный логгер
_vlm_logger = VLMLogger()


def get_vlm_logger() -> VLMLogger:
    """Получить логгер"""
    return _vlm_logger
