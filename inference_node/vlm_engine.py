"""
Движок VLM-инференса на базе Qwen3-VL через vLLM
"""
import asyncio
import base64
import json
import re
import time
import io
from typing import List, Dict, Any, Optional
from datetime import datetime
from dataclasses import asdict

import torch
from PIL import Image
import numpy as np

try:
    from vllm import LLM, SamplingParams
    from qwen_vl_utils import process_vision_info
    VLLM_AVAILABLE = True
except ImportError:
    VLLM_AVAILABLE = False
    print("[WARNING] vLLM или qwen-vl-utils не установлены. Используется режим mock.")

from shared.protocol import (
    FrameAnalysis, Detection, ThreatLevel, 
    WeaponClass, GripType, Hand, KeyframeRequest
)
from shared.config import InferenceNodeConfig


class VLMEngine:
    """Движок инференса VLM"""
    
    def __init__(self, config: InferenceNodeConfig):
        self.config = config
        self.model = None
        self.sampling_params = None
        self._ready = False
        self._lock = asyncio.Lock()
        
    async def initialize(self):
        """Инициализация модели"""
        if not VLLM_AVAILABLE:
            print("[VLMEngine] Режим MOCK - vLLM не доступен")
            self._ready = True
            return
            
        print(f"[VLMEngine] Загрузка модели: {self.config.model_path}")
        
        # Загрузка модели через vLLM
        self.model = LLM(
            model=self.config.model_path,
            tensor_parallel_size=self.config.tensor_parallel_size,
            gpu_memory_utilization=self.config.gpu_memory_utilization,
            max_model_len=self.config.max_model_len,
            dtype="fp8",
            trust_remote_code=True,
        )
        
        # Параметры семплирования
        self.sampling_params = SamplingParams(
            temperature=0.1,
            max_tokens=1024,
            stop=["<|im_end|>"],
        )
        
        # Прогрев модели
        print("[VLMEngine] Прогрев модели...")
        dummy_image = Image.new('RGB', (1280, 720), color='red')
        await self._analyze_single(dummy_image, self.config.default_prompt)
        
        self._ready = True
        print("[VLMEngine] Модель готова к работе")
    
    def is_ready(self) -> bool:
        return self._ready
    
    async def analyze_frame(
        self, 
        request: KeyframeRequest,
        custom_prompt: Optional[str] = None
    ) -> FrameAnalysis:
        """Анализ кадра"""
        start_time = time.time()
        
        # Декодируем изображение
        try:
            image_data = base64.b64decode(request.image_base64)
            image = Image.open(io.BytesIO(image_data))
        except Exception as e:
            print(f"[VLMEngine] Ошибка декодирования изображения: {e}")
            return FrameAnalysis(
                frame_timestamp=request.timestamp,
                camera_id=request.camera_id,
                detections=[],
                processing_time_ms=(time.time() - start_time) * 1000,
                inference_node_id="error"
            )
        
        # Ресайз если нужно
        if image.size[0] > 1920 or image.size[1] > 1080:
            image.thumbnail((1920, 1080), Image.LANCZOS)
        
        prompt = custom_prompt or self.config.default_prompt
        
        async with self._lock:
            detections = await self._analyze_single(image, prompt)
        
        processing_time = (time.time() - start_time) * 1000
        
        return FrameAnalysis(
            frame_timestamp=request.timestamp,
            camera_id=request.camera_id,
            detections=detections,
            processing_time_ms=processing_time,
            inference_node_id="inference_01"
        )
    
    async def _analyze_single(
        self, 
        image: Image.Image, 
        prompt: str
    ) -> List[Detection]:
        """Анализ одного изображения"""
        
        if not VLLM_AVAILABLE:
            # Mock режим для тестирования
            return self._mock_detect(image)
        
        # Конвертация изображения в base64
        buffered = io.BytesIO()
        image.convert('RGB').save(buffered, format="JPEG", quality=85)
        img_base64 = base64.b64encode(buffered.getvalue()).decode()
        
        # Формируем сообщение для Qwen3-VL
        messages = [{
            "role": "user",
            "content": [
                {"type": "image", "image": f"data:image/jpeg;base64,{img_base64}"},
                {"type": "text", "text": prompt}
            ]
        }]
        
        try:
            # Инференс через vLLM
            from vllm.entrypoints.chat_utils import parse_chat_messages
            
            prompt_text = self.model.get_tokenizer().apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            
            outputs = self.model.generate(
                [prompt_text],
                sampling_params=self.sampling_params
            )
            
            response_text = outputs[0].outputs[0].text
            
            # Парсим JSON из ответа
            detections = self._parse_vlm_response(response_text)
            return detections
            
        except Exception as e:
            print(f"[VLMEngine] Ошибка инференса: {e}")
            return []
    
    def _parse_vlm_response(self, response: str) -> List[Detection]:
        """Парсинг ответа VLM в структурированный формат"""
        detections = []
        
        # Ищем JSON в ответе
        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group())
                
                # Обработка различных форматов ответа
                if "detections" in data:
                    items = data["detections"]
                elif isinstance(data, list):
                    items = data
                else:
                    items = [data]
                
                for item in items:
                    try:
                        bbox = item.get("bbox") or item.get("object_bbox") or [0, 0, 100, 100]
                        
                        detection = Detection(
                            object_bbox=bbox,
                            hand_contact_bbox=item.get("hand_contact_bbox"),
                            weapon_class=WeaponClass(item.get("weapon_class", "unknown")),
                            grip_type=GripType(item["grip_type"]) if item.get("grip_type") else None,
                            hand=Hand(item["hand"]) if item.get("hand") else None,
                            threat_level=ThreatLevel(item.get("threat_level", "none")),
                            confidence=item.get("confidence", 0.5),
                            reasoning=item.get("reasoning", "")
                        )
                        detections.append(detection)
                    except Exception as e:
                        print(f"[VLMEngine] Ошибка парсинга детекции: {e}")
                        continue
                        
            except json.JSONDecodeError as e:
                print(f"[VLMEngine] Ошибка парсинга JSON: {e}")
        
        return detections
    
    def _mock_detect(self, image: Image.Image) -> List[Detection]:
        """Mock детекция для тестирования без GPU"""
        import random
        
        # Случайная детекция с вероятностью 30%
        if random.random() < 0.3:
            return [
                Detection(
                    object_bbox=[100, 150, 300, 400],
                    hand_contact_bbox=[280, 380, 300, 400],
                    weapon_class=WeaponClass.FIREARM,
                    grip_type=GripType.COMBAT_GRIP,
                    hand=Hand.RIGHT,
                    threat_level=ThreatLevel.CRITICAL,
                    confidence=0.94,
                    reasoning="Finger on trigger guard, aggressive stance (MOCK)"
                )
            ]
        return []
    
    async def answer_query(
        self, 
        image: Image.Image, 
        query: str,
        click_coords: Optional[tuple] = None
    ) -> str:
        """Ответ на интерактивный запрос"""
        
        if not VLLM_AVAILABLE:
            return f"[MOCK] Ответ на вопрос: {query}"
        
        # Конвертация изображения
        buffered = io.BytesIO()
        image.convert('RGB').save(buffered, format="JPEG", quality=85)
        img_base64 = base64.b64encode(buffered.getvalue()).decode()
        
        # Добавляем координаты клика если есть
        context = ""
        if click_coords:
            context = f" User clicked at coordinates ({click_coords[0]}, {click_coords[1]})."
        
        messages = [{
            "role": "user",
            "content": [
                {"type": "image", "image": f"data:image/jpeg;base64,{img_base64}"},
                {"type": "text", "text": f"{query}{context} Answer concisely in 1-2 sentences."}
            ]
        }]
        
        try:
            prompt_text = self.model.get_tokenizer().apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            
            outputs = self.model.generate(
                [prompt_text],
                sampling_params=self.sampling_params
            )
            
            return outputs[0].outputs[0].text.strip()
            
        except Exception as e:
            print(f"[VLMEngine] Ошибка запроса: {e}")
            return "Analysis error occurred"
