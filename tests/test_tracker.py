#!/usr/bin/env python3
"""
Тесты для трекера
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web_node.tracker import SimpleTracker, TrackedObject, TemporalTracker
from shared.protocol import Detection, ThreatLevel, WeaponClass


def test_iou_calculation():
    """Тест вычисления IoU"""
    tracker = SimpleTracker()
    
    # Полное перекрытие
    iou1 = tracker.compute_iou([0, 0, 100, 100], [0, 0, 100, 100])
    assert abs(iou1 - 1.0) < 0.01, f"Expected IoU=1.0, got {iou1}"
    
    # 50% перекрытие
    iou2 = tracker.compute_iou([0, 0, 100, 100], [50, 0, 150, 100])
    assert abs(iou2 - 0.33) < 0.05, f"Expected IoU~0.33, got {iou2}"
    
    # Нет перекрытия
    iou3 = tracker.compute_iou([0, 0, 100, 100], [200, 200, 300, 300])
    assert iou3 == 0.0, f"Expected IoU=0.0, got {iou3}"
    
    print("✓ IoU calculation test passed")


def test_tracker_update():
    """Тест обновления трекера"""
    tracker = SimpleTracker(iou_threshold=0.3)
    
    # Первая детекция
    det1 = Detection(
        object_bbox=[100, 100, 200, 200],
        threat_level=ThreatLevel.HIGH,
        weapon_class=WeaponClass.FIREARM,
        confidence=0.9
    )
    
    tracks = tracker.update([det1])
    assert len(tracks) == 1
    assert tracks[0].track_id == 1
    
    # Вторая детекция рядом (должна обновить тот же трек)
    det2 = Detection(
        object_bbox=[105, 105, 205, 205],  # Смещение на 5 пикселей
        threat_level=ThreatLevel.HIGH,
        weapon_class=WeaponClass.FIREARM,
        confidence=0.92
    )
    
    tracks = tracker.update([det2])
    assert len(tracks) == 1
    assert tracks[0].track_id == 1  # Тот же ID
    
    # bbox должен быть сглажен (EMA)
    # Оригинал [100, 100, 200, 200], новый [105, 105, 205, 205]
    # EMA с alpha=0.4: new * 0.4 + old * 0.6
    expected_x1 = 105 * 0.4 + 100 * 0.6
    assert abs(tracks[0].bbox[0] - expected_x1) < 0.1
    
    print("✓ Tracker update test passed")


def test_multiple_tracks():
    """Тест нескольких треков"""
    tracker = SimpleTracker(iou_threshold=0.3)
    
    # Две детекции далеко друг от друга
    det1 = Detection(object_bbox=[100, 100, 200, 200], threat_level=ThreatLevel.HIGH, weapon_class=WeaponClass.FIREARM, confidence=0.9)
    det2 = Detection(object_bbox=[400, 400, 500, 500], threat_level=ThreatLevel.LOW, weapon_class=WeaponClass.TOOL, confidence=0.7)
    
    tracks = tracker.update([det1, det2])
    assert len(tracks) == 2
    assert tracks[0].track_id != tracks[1].track_id
    
    print("✓ Multiple tracks test passed")


def test_ema_smoothing():
    """Тест EMA сглаживания"""
    track = TrackedObject(
        track_id=1,
        bbox=[100, 100, 200, 200],
        threat_level=ThreatLevel.HIGH,
        weapon_class="firearm",
        confidence=0.9,
        last_update=0
    )
    
    # Обновляем несколько раз
    track.update([110, 110, 210, 210], alpha=0.4)
    track.update([120, 120, 220, 220], alpha=0.4)
    
    # Проверяем историю
    assert len(track.bbox_history) == 2
    
    print("✓ EMA smoothing test passed")


if __name__ == "__main__":
    print("Running tracker tests...\n")
    
    test_iou_calculation()
    test_tracker_update()
    test_multiple_tracks()
    test_ema_smoothing()
    
    print("\n✅ All tracker tests passed!")
