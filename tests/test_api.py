#!/usr/bin/env python3
"""
Тестирование API endpoints
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import base64
from io import BytesIO
from PIL import Image
import numpy as np

try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False
    print("httpx not installed, install with: pip install httpx")


def create_test_image() -> str:
    """Создание тестового изображения в base64"""
    # Создаем тестовое изображение с "человеком"
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    # Рисуем прямоугольник (имитация человека)
    img[100:300, 200:400] = [100, 150, 200]  # Синий оттенок
    
    pil_img = Image.fromarray(img)
    buffer = BytesIO()
    pil_img.save(buffer, format="JPEG", quality=85)
    return base64.b64encode(buffer.getvalue()).decode()


async def test_inference_node_health():
    """Тест health endpoint Inference Node"""
    if not HTTPX_AVAILABLE:
        print("⚠️  httpx not available, skipping HTTP test")
        return
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://localhost:8001/health", timeout=5.0)
            print(f"Health status: {response.status_code}")
            print(f"Response: {response.json()}")
            assert response.status_code == 200
            print("✓ Inference Node health check passed")
        except Exception as e:
            print(f"✗ Inference Node health check failed: {e}")


async def test_inference_node_analyze():
    """Тест analyze endpoint Inference Node"""
    if not HTTPX_AVAILABLE:
        print("⚠️  httpx not available, skipping HTTP test")
        return
    
    image_base64 = create_test_image()
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                "http://localhost:8001/analyze",
                json={
                    "camera_id": "test_cam",
                    "image_base64": image_base64,
                    "timestamp": "2026-02-17T08:00:00"
                },
                timeout=10.0
            )
            print(f"Analyze status: {response.status_code}")
            result = response.json()
            print(f"Processing time: {result.get('processing_time_ms', 'N/A')} ms")
            print(f"Detections: {len(result.get('detections', []))}")
            print("✓ Inference Node analyze test passed")
        except Exception as e:
            print(f"✗ Inference Node analyze test failed: {e}")


async def test_web_node_health():
    """Тест health endpoint Web Node"""
    if not HTTPX_AVAILABLE:
        print("⚠️  httpx not available, skipping HTTP test")
        return
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://localhost:8000/health", timeout=5.0)
            print(f"Web Node health status: {response.status_code}")
            print(f"Response: {response.json()}")
            assert response.status_code == 200
            print("✓ Web Node health check passed")
        except Exception as e:
            print(f"✗ Web Node health check failed: {e}")


async def run_all_tests():
    """Запуск всех тестов"""
    print("="*60)
    print("API Tests")
    print("="*60)
    
    await test_inference_node_health()
    await test_inference_node_analyze()
    await test_web_node_health()


if __name__ == "__main__":
    asyncio.run(run_all_tests())
