#!/usr/bin/env python3
"""
Тесты для протокола коммуникации
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.protocol import (
    Detection, FrameAnalysis, ThreatLevel, WeaponClass, 
    GripType, Hand, WebSocketMessage, MessageType
)


def test_detection_serialization():
    """Тест сериализации Detection"""
    det = Detection(
        object_bbox=[100, 150, 300, 400],
        hand_contact_bbox=[280, 380, 300, 400],
        weapon_class=WeaponClass.FIREARM,
        grip_type=GripType.COMBAT_GRIP,
        hand=Hand.RIGHT,
        threat_level=ThreatLevel.CRITICAL,
        confidence=0.94,
        reasoning="Test reasoning"
    )
    
    # Сериализация
    data = det.to_dict()
    assert data["weapon_class"] == "firearm"
    assert data["threat_level"] == "critical"
    
    # Десериализация
    det2 = Detection.from_dict(data)
    assert det2.weapon_class == WeaponClass.FIREARM
    assert det2.confidence == 0.94
    
    print("✓ Detection serialization test passed")


def test_frame_analysis_serialization():
    """Тест сериализации FrameAnalysis"""
    analysis = FrameAnalysis(
        frame_timestamp="2026-02-17T07:45:30.123456",
        camera_id="cam_01",
        detections=[
            Detection(
                object_bbox=[100, 150, 300, 400],
                threat_level=ThreatLevel.HIGH,
                weapon_class=WeaponClass.COLD_WEAPON,
                confidence=0.85
            )
        ],
        processing_time_ms=1250.5,
        inference_node_id="node_01"
    )
    
    data = analysis.to_dict()
    assert data["camera_id"] == "cam_01"
    assert len(data["detections"]) == 1
    
    analysis2 = FrameAnalysis.from_dict(data)
    assert analysis2.processing_time_ms == 1250.5
    
    print("✓ FrameAnalysis serialization test passed")


def test_websocket_message():
    """Тест WebSocket сообщений"""
    msg = WebSocketMessage(
        msg_type=MessageType.ANALYSIS_RESULT,
        payload={"test": "data"}
    )
    
    json_str = msg.to_json()
    msg2 = WebSocketMessage.from_json(json_str)
    
    assert msg2.msg_type == MessageType.ANALYSIS_RESULT
    assert msg2.payload["test"] == "data"
    
    print("✓ WebSocket message test passed")


def test_threat_level_enum():
    """Тест enum ThreatLevel"""
    assert ThreatLevel.CRITICAL.value == "critical"
    assert ThreatLevel.HIGH.value == "high"
    
    # Проверка сравнения
    levels = [ThreatLevel.LOW, ThreatLevel.CRITICAL, ThreatLevel.HIGH]
    levels.sort(key=lambda x: [ThreatLevel.NONE, ThreatLevel.LOW, ThreatLevel.HIGH, ThreatLevel.CRITICAL].index(x))
    
    print("✓ ThreatLevel enum test passed")


if __name__ == "__main__":
    print("Running protocol tests...\n")
    
    test_detection_serialization()
    test_frame_analysis_serialization()
    test_websocket_message()
    test_threat_level_enum()
    
    print("\n✅ All tests passed!")
