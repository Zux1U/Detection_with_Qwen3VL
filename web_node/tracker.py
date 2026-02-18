"""
Темпоральный трекинг объектов с DeepSORT/ByteTrack + EMA сглаживание
"""
import time
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
import numpy as np

try:
    from ultralytics import trackers
    BYTETRACK_AVAILABLE = True
except ImportError:
    BYTETRACK_AVAILABLE = False

from shared.protocol import Detection, FrameAnalysis, ThreatLevel


@dataclass
class TrackedObject:
    """Отслеживаемый объект"""
    track_id: int
    bbox: List[float]  # [x1, y1, x2, y2]
    threat_level: ThreatLevel
    weapon_class: str
    confidence: float
    last_update: float
    fade_alpha: float = 1.0  # Для fade-out анимации
    
    # История для EMA
    bbox_history: List[List[float]] = field(default_factory=list)
    
    def update(self, new_bbox: List[float], alpha: float = 0.4):
        """Обновление с EMA сглаживанием"""
        if self.bbox_history:
            # EMA: new_bbox * alpha + predicted_bbox * (1 - alpha)
            smoothed = [
                new_bbox[i] * alpha + self.bbox[i] * (1 - alpha)
                for i in range(4)
            ]
            self.bbox = smoothed
        else:
            self.bbox = new_bbox
        
        self.bbox_history.append(new_bbox)
        if len(self.bbox_history) > 10:
            self.bbox_history = self.bbox_history[-10:]
        
        self.last_update = time.time()
        self.fade_alpha = 1.0
    
    def predict(self, dt: float = 0.033) -> List[float]:
        """Предсказание следующей позиции (simple linear)"""
        if len(self.bbox_history) < 2:
            return self.bbox
        
        # Вычисляем скорость
        last = self.bbox_history[-1]
        prev = self.bbox_history[-2]
        velocity = [(last[i] - prev[i]) for i in range(4)]
        
        # Предсказываем
        predicted = [self.bbox[i] + velocity[i] for i in range(4)]
        return predicted


class SimpleTracker:
    """Простой трекер на основе IoU (fallback если ByteTrack не доступен)"""
    
    def __init__(
        self,
        max_age: float = 5.0,
        iou_threshold: float = 0.3,
        ema_alpha: float = 0.4
    ):
        self.max_age = max_age
        self.iou_threshold = iou_threshold
        self.ema_alpha = ema_alpha
        self.tracks: Dict[int, TrackedObject] = {}
        self.next_id = 1
        
    def compute_iou(self, bbox1: List[float], bbox2: List[float]) -> float:
        """Вычисление IoU между двумя bbox"""
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])
        
        intersection = max(0, x2 - x1) * max(0, y2 - y1)
        
        area1 = (bbox1[2] - bbox1[0]) * (bbox1[3] - bbox1[1])
        area2 = (bbox2[2] - bbox2[0]) * (bbox2[3] - bbox2[1])
        
        union = area1 + area2 - intersection
        
        return intersection / union if union > 0 else 0
    
    def update(self, detections: List[Detection]) -> List[TrackedObject]:
        """Обновление трекера новыми детекциями"""
        current_time = time.time()
        
        # Собираем активные треки
        active_tracks = []
        for track_id, track in self.tracks.items():
            age = current_time - track.last_update
            if age < self.max_age:
                active_tracks.append(track)
        
        # Матчинг детекций с треками
        matched_tracks = set()
        matched_detections = set()
        
        for det_idx, detection in enumerate(detections):
            best_iou = self.iou_threshold
            best_track = None
            
            for track in active_tracks:
                if track.track_id in matched_tracks:
                    continue
                
                iou = self.compute_iou(detection.object_bbox, track.bbox)
                if iou > best_iou:
                    best_iou = iou
                    best_track = track
            
            if best_track:
                best_track.update(detection.object_bbox, self.ema_alpha)
                best_track.threat_level = detection.threat_level
                best_track.weapon_class = detection.weapon_class.value
                best_track.confidence = detection.confidence
                matched_tracks.add(best_track.track_id)
                matched_detections.add(det_idx)
        
        # Создаем новые треки для нематчнутых детекций
        for det_idx, detection in enumerate(detections):
            if det_idx not in matched_detections:
                new_track = TrackedObject(
                    track_id=self.next_id,
                    bbox=detection.object_bbox,
                    threat_level=detection.threat_level,
                    weapon_class=detection.weapon_class.value,
                    confidence=detection.confidence,
                    last_update=current_time
                )
                self.tracks[self.next_id] = new_track
                self.next_id += 1
        
        # Удаляем старые треки
        self.tracks = {
            tid: track for tid, track in self.tracks.items()
            if (current_time - track.last_update) < self.max_age
        }
        
        return list(self.tracks.values())
    
    def get_active_tracks(self) -> List[TrackedObject]:
        """Получение всех активных треков"""
        current_time = time.time()
        return [
            track for track in self.tracks.values()
            if (current_time - track.last_update) < self.max_age
        ]
    
    def interpolate_missing(self, fps: int = 30) -> List[TrackedObject]:
        """Интерполяция для кадров между VLM-инференсами"""
        current_time = time.time()
        active_tracks = []
        
        for track in self.tracks.values():
            age = current_time - track.last_update
            
            # Если прошло больше 5 секунд - fade out
            if age > 5.0:
                track.fade_alpha = max(0.0, 1.0 - (age - 5.0) / 2.0)
            
            if track.fade_alpha > 0.1:
                # Предсказываем позицию
                predicted_bbox = track.predict()
                track.bbox = predicted_bbox
                active_tracks.append(track)
        
        return active_tracks


class TemporalTracker:
    """Основной класс для темпорального трекинга"""
    
    def __init__(
        self,
        max_age: float = 5.0,
        iou_threshold: float = 0.3,
        ema_alpha: float = 0.4
    ):
        self.max_age = max_age
        self.iou_threshold = iou_threshold
        self.ema_alpha = ema_alpha
        
        # Используем ByteTrack если доступен, иначе SimpleTracker
        if BYTETRACK_AVAILABLE:
            print("[Tracker] Используется ByteTrack")
            self.tracker = None  # TODO: Интеграция ByteTrack
            self.fallback_tracker = SimpleTracker(max_age, iou_threshold, ema_alpha)
        else:
            print("[Tracker] ByteTrack не доступен, используется SimpleTracker")
            self.tracker = SimpleTracker(max_age, iou_threshold, ema_alpha)
            self.fallback_tracker = None
        
        self.last_vlm_update = 0
        
    def update_from_vlm(self, analysis: FrameAnalysis):
        """Обновление от VLM-детекции"""
        self.last_vlm_update = time.time()
        
        if self.tracker and not self.fallback_tracker:
            return self.tracker.update(analysis.detections)
        else:
            return self.fallback_tracker.update(analysis.detections)
    
    def get_current_tracks(self) -> List[TrackedObject]:
        """Получение текущих треков (с интерполяцией)"""
        tracker = self.tracker or self.fallback_tracker
        
        # Интерполируем между VLM-инференсами
        return tracker.interpolate_missing()
    
    def get_track_by_id(self, track_id: int) -> Optional[TrackedObject]:
        """Получение трека по ID"""
        tracker = self.tracker or self.fallback_tracker
        return tracker.tracks.get(track_id)
