"""
HTTP клиент для работы с vLLM API напрямую
"""
import asyncio
import base64
import json
import time
import io
from typing import Optional, Callable, List, Dict, Any
from datetime import datetime

import httpx
import numpy as np
from PIL import Image

from shared.protocol import FrameAnalysis, Detection, ThreatLevel, WeaponClass, GripType, Hand
from .settings import get_vlm_prompt, get_settings
from .vlm_logger import get_vlm_logger


class VLLMClient:
    """Клиент для работы с vLLM API (HTTP)"""
    
    def __init__(
        self,
        api_url: str = "http://localhost:8000/v1",
        model: str = "Qwen/Qwen3-VL-30B-A3B-Instruct-FP8",
        max_tokens: int = 1024,
        temperature: float = 0.1,
        on_analysis_result: Optional[Callable] = None,
        on_error: Optional[Callable] = None,
        timeout: float = 30.0
    ):
        self.api_url = api_url.rstrip('/')
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.timeout = timeout
        
        self.on_analysis_result = on_analysis_result
        self.on_error = on_error
        
        self.is_available = False
        self.processing_queue = asyncio.Queue(maxsize=10)
        self._stop_event = asyncio.Event()
        self._processor_task: Optional[asyncio.Task] = None
        
        # Промпт по умолчанию для детекции оружия
        self.default_detection_prompt = """Analyze this image carefully. Locate all persons holding objects that could be weapons.

For each object detected, provide:
- bounding box coordinates [x1, y1, x2, y2] in normalized coordinates (0-1)
- weapon classification: firearm, cold_weapon (knife, etc.), tool, or unknown
- grip type: combat_grip, casual_grip, utility_grip, or concealed
- which hand: left, right, or both
- threat level: critical, high, low, or none

Return ONLY a JSON object in this exact format:
{
  "detections": [
    {
      "object_bbox": [x1, y1, x2, y2],
      "weapon_class": "firearm|cold_weapon|tool|unknown",
      "grip_type": "combat_grip|casual_grip|utility_grip|concealed",
      "hand": "left|right|both",
      "threat_level": "critical|high|low|none",
      "reasoning": "brief explanation"
    }
  ]
}

If no threats detected, return {"detections": []}"""

    async def initialize(self):
        """Инициализация - проверка доступности vLLM"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.api_url}/models",
                    timeout=5.0
                )
                if response.status_code == 200:
                    self.is_available = True
                    print(f"[VLLMClient] Connected to vLLM at {self.api_url}")
                    # Запускаем обработчик очереди
                    self._processor_task = asyncio.create_task(self._queue_processor())
                else:
                    print(f"[VLLMClient] vLLM not available: {response.status_code}")
        except Exception as e:
            print(f"[VLLMClient] Failed to connect to vLLM: {e}")
            self.is_available = False
    
    async def close(self):
        """Закрытие клиента"""
        self._stop_event.set()
        if self._processor_task:
            self._processor_task.cancel()
            try:
                await self._processor_task
            except asyncio.CancelledError:
                pass
    
    async def _queue_processor(self):
        """Обработчик очереди кадров"""
        print("[VLLMClient] Queue processor started")
        
        while not self._stop_event.is_set():
            try:
                # Ждем задачу из очереди с таймаутом
                try:
                    task = await asyncio.wait_for(
                        self.processing_queue.get(),
                        timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue
                
                # Обрабатываем
                await self._process_frame(task)
                
            except Exception as e:
                print(f"[VLLMClient] Queue processor error: {e}")
    
    async def _process_frame(self, task: dict):
        """Обработка одного кадра"""
        camera_id = task["camera_id"]
        timestamp = task["timestamp"]
        image_base64 = task["image_base64"]
        
        print(f"[VLLMClient] 🔄 Анализ кадра от {camera_id}...")
        start_time = time.time()
        
        try:
            result = await self.analyze_image(image_base64)
            processing_time = (time.time() - start_time) * 1000
            
            print(f"[VLLMClient] ✅ Анализ завершен: {len(result)} объектов, {processing_time:.1f}ms")
            
            # Логируем результат
            logger = get_vlm_logger()
            logger.log_complete(len(result), processing_time)
            
            analysis = FrameAnalysis(
                frame_timestamp=timestamp,
                camera_id=camera_id,
                detections=result,
                processing_time_ms=processing_time,
                inference_node_id="vllm_direct"
            )
            
            if self.on_analysis_result:
                self.on_analysis_result(analysis.to_dict())
                
        except Exception as e:
            print(f"[VLLMClient] ❌ Frame processing error: {e}")
            import traceback
            traceback.print_exc()
            if self.on_error:
                self.on_error({"error": str(e)})
    
    async def analyze_image(self, image_base64: str, custom_prompt: str = None) -> List[Detection]:
        """
        Анализ изображения через vLLM API
        
        Args:
            image_base64: Изображение в base64
            custom_prompt: Кастомный промпт (опционально)
            
        Returns:
            Список Detection объектов
        """
        # Используем кастомный промпт или берем из настроек
        if custom_prompt:
            prompt = custom_prompt
        else:
            prompt = get_vlm_prompt()
        
        # ЛОГ: Сохраняем промпт
        logger = get_vlm_logger()
        logger.log_prompt(prompt)
        
        # Показываем какой промпт реально используется
        settings = get_settings()
        print(f"\n[DEBUG] Текущий detection_prompt: {settings.detection_prompt[:60]}...")
        
        print(f"\n{'='*60}")
        print(f"[VLLM] 📤 ОТПРАВКА ЗАПРОСА:")
        print(f"{'='*60}")
        print(f"Промпт: {prompt[:200]}...")
        print(f"Размер изображения: {len(image_base64)} bytes")
        print(f"{'='*60}\n")
        
        # Формируем сообщение для Qwen3-VL
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_base64}"
                        }
                    },
                    {
                        "type": "text",
                        "text": prompt
                    }
                ]
            }
        ]
        
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": False
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.api_url}/chat/completions",
                json=payload,
                timeout=self.timeout
            )
            
            if response.status_code != 200:
                raise Exception(f"vLLM error: {response.status_code} - {response.text}")
            
            result = response.json()
            
            # Извлекаем ответ
            if "choices" in result and len(result["choices"]) > 0:
                content = result["choices"][0]["message"]["content"]
                
                # ЛОГ: Сохраняем и показываем ответ
                logger.log_response(content)
                
                print(f"\n{'='*60}")
                print(f"[VLLM] 📥 ОТВЕТ МОДЕЛИ:")
                print(f"{'='*60}")
                print(content[:1000])  # Первые 1000 символов
                if len(content) > 1000:
                    print("... [truncated]")
                print(f"{'='*60}\n")
                
                return self._parse_vlm_response(content, logger)
            
            return []
    
    def _parse_vlm_response(self, response: str, logger=None) -> List[Detection]:
        """Парсинг ответа VLM в список Detection"""
        import re
        import time
        
        detections = []
        
        # Ищем JSON в ответе
        # Пробуем найти JSON между ```json и ```
        json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            # Ищем любой JSON объект
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                json_str = json_match.group()
            else:
                return []
        
        try:
            data = json.loads(json_str)
            
            items = data.get("detections", [])
            if not isinstance(items, list):
                items = [items] if items else []
            
            for item in items:
                try:
                    bbox = item.get("object_bbox") or item.get("bbox") or [0, 0, 100, 100]
                    
                    # Нормализация bbox если нужно
                    if any(coord > 1 for coord in bbox):
                        # Предполагаем 0-1000 или пиксели, нормализуем в 0-1
                        if max(bbox) <= 1000:
                            bbox = [coord / 1000 for coord in bbox]
                        else:
                            # Пиксели - не можем нормализовать без размера изображения
                            pass
                    
                    detection = Detection(
                        object_bbox=bbox,
                        hand_contact_bbox=item.get("hand_contact_bbox"),
                        weapon_class=WeaponClass(item.get("weapon_class", "unknown")),
                        grip_type=GripType(item["grip_type"]) if item.get("grip_type") else None,
                        hand=Hand(item["hand"]) if item.get("hand") else None,
                        threat_level=ThreatLevel(item.get("threat_level", "none")),
                        confidence=item.get("confidence", 0.8),
                        reasoning=item.get("reasoning", "")
                    )
                    detections.append(detection)
                    
                except Exception as e:
                    print(f"[VLLMClient] Error parsing detection: {e}")
                    continue
                    
        except json.JSONDecodeError as e:
            print(f"[VLLMClient] JSON parse error: {e}")
            print(f"[VLLMClient] Response was: {response[:500]}...")
        
        # ЛОГ: Показываем распарсенные детекции
        if detections:
            print(f"\n{'='*60}")
            print(f"[VLLM] ✅ РАСПАРСЕНО {len(detections)} ОБЪЕКТОВ:")
            print(f"{'='*60}")
            for i, det in enumerate(detections, 1):
                print(f"  {i}. {det.reasoning or 'N/A'}")
                print(f"     BBox: [{', '.join(f'{x:.2f}' for x in det.object_bbox)}]")
                print(f"     Confidence: {det.confidence:.2%}")
                print(f"     Threat: {det.threat_level.value}")
            print(f"{'='*60}\n")
        else:
            print(f"\n[VLLM] ⚠️ Нет детекций в ответе\n")
        
        return detections
    
    async def send_query(self, image_base64: str, query: str, 
                        click_coordinates: tuple = None) -> str:
        """
        Интерактивный запрос к модели
        
        Args:
            image_base64: Изображение в base64
            query: Вопрос пользователя
            click_coordinates: Координаты клика (x, y)
            
        Returns:
            Текстовый ответ модели
        """
        # Добавляем контекст координат если есть
        context = ""
        if click_coordinates:
            context = f" The user clicked at coordinates ({click_coordinates[0]}, {click_coordinates[1]}) in the image."
        
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_base64}"
                        }
                    },
                    {
                        "type": "text",
                        "text": f"{query}{context} Answer concisely in 1-2 sentences."
                    }
                ]
            }
        ]
        
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 256,
            "temperature": 0.1,
            "stream": False
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.api_url}/chat/completions",
                json=payload,
                timeout=self.timeout
            )
            
            if response.status_code != 200:
                raise Exception(f"vLLM error: {response.status_code}")
            
            result = response.json()
            
            if "choices" in result and len(result["choices"]) > 0:
                return result["choices"][0]["message"]["content"]
            
            return "No response from model"
    
    async def submit_frame(self, camera_id: str, timestamp: str, 
                          image_base64: str, context: list = None):
        """
        Добавление кадра в очередь на анализ
        
        Returns:
            True если добавлено в очередь, False если очередь полна
        """
        if self.processing_queue.qsize() >= 10:
            # Очередь полна - удаляем старые задачи
            try:
                while self.processing_queue.qsize() > 8:
                    self.processing_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        
        try:
            await self.processing_queue.put({
                "camera_id": camera_id,
                "timestamp": timestamp,
                "image_base64": image_base64,
                "context": context or []
            })
            return True
        except Exception as e:
            print(f"[VLLMClient] Failed to submit frame: {e}")
            return False
