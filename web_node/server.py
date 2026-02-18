"""
Web Node Server - основной сервер веб-узла
WebSocket сервер для клиентов, HTTP API, интеграция с vLLM напрямую
"""
import asyncio
import base64
import json
import sqlite3
import os
import io
import threading
from datetime import datetime, timedelta
from typing import Set, Dict, Any, Optional
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, StreamingResponse
import uvicorn
import cv2
import numpy as np
from PIL import Image

from shared.protocol import FrameAnalysis, Detection, ThreatLevel
from shared.config import WebNodeConfig, load_config_from_env

from .capture import RTSPFramebufferCapture, MotionEvent
from .tracker import TemporalTracker, TrackedObject
from .vllm_client import VLLMClient
from .settings import get_settings, update_settings, DetectionSettings
from .vlm_logger import get_vlm_logger

# Читаем HTML шаблон один раз при старте
import os
_html_path = os.path.join(os.path.dirname(__file__), 'ui_static.html')
with open(_html_path) as f:
    HTML_TEMPLATE = f.read()


class WebNodeServer:
    """Основной сервер Web Node"""
    
    def __init__(self, config: WebNodeConfig):
        self.config = config
        self.app = self._create_app()
        
        # RTSP захват
        rtsp_url = config.rtsp_url or self._build_rtsp_url()
        self.capture = RTSPFramebufferCapture(
            rtsp_url=rtsp_url,
            resolution=config.stream_resolution,
            fps=config.stream_fps,
            motion_threshold=config.motion_threshold,
            motion_interval=config.motion_min_interval,
            buffer_seconds=config.buffer_seconds,
            on_keyframe=self._on_keyframe,
            on_motion=self._on_motion
        )
        
        # Трекер
        self.tracker = TemporalTracker(
            max_age=config.tracking_max_age,
            iou_threshold=config.tracking_iou_threshold
        )
        
        # HTTP клиент для vLLM (прямое подключение)
        self.vllm_client = VLLMClient(
            api_url=config.vllm_api_url,
            model=config.vllm_model,
            max_tokens=config.vlm_max_tokens,
            temperature=config.vlm_temperature,
            on_analysis_result=self._on_analysis_result,
            on_error=self._on_inference_error
        )
        
        # WebSocket соединения с браузерами
        self.browser_connections: Set[WebSocket] = set()
        
        # Event loop для безопасных вызовов из других потоков
        # Будет установлен при старте
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_ready = threading.Event()
        
        # Последние детекции для отрисовки в MJPEG
        self._last_detections: list = []
        
        # База данных
        self.db_path = config.log_db_path
        self._init_database()
        
        # Состояние
        self.ai_online = False
        self.current_detections: list = []
        self.detection_history: list = []  # Для таймлайна
        
    def _build_rtsp_url(self) -> str:
        """Построение RTSP URL"""
        if self.config.rtsp_username and self.config.rtsp_password:
            return f"rtsp://{self.config.rtsp_username}:{self.config.rtsp_password}@{self.config.rtsp_ip}:554/Streaming/Channels/{self.config.rtsp_channel}"
        return f"rtsp://{self.config.rtsp_ip}:554/Streaming/Channels/{self.config.rtsp_channel}"
    
    def _init_database(self):
        """Инициализация SQLite БД"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS detections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                camera_id TEXT,
                threat_level TEXT,
                weapon_class TEXT,
                confidence REAL,
                bbox TEXT,
                reasoning TEXT,
                screenshot_path TEXT,
                processing_time_ms REAL
            )
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_timestamp ON detections(timestamp)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_threat ON detections(threat_level)
        ''')
        
        conn.commit()
        conn.close()
        print(f"[DB] База данных инициализирована: {self.db_path}")
    
    def _save_detection(self, analysis: FrameAnalysis, screenshot: bytes = None):
        """Сохранение детекции в БД"""
        # Сохраняем только high и critical
        for det in analysis.detections:
            if det.threat_level in [ThreatLevel.HIGH, ThreatLevel.CRITICAL]:
                # Сохраняем скриншот
                screenshot_path = None
                if screenshot:
                    ss_dir = Path("screenshots")
                    ss_dir.mkdir(exist_ok=True)
                    screenshot_path = str(ss_dir / f"{analysis.frame_timestamp.replace(':', '-')}.jpg")
                    with open(screenshot_path, "wb") as f:
                        f.write(screenshot)
                
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO detections 
                    (timestamp, camera_id, threat_level, weapon_class, confidence, 
                     bbox, reasoning, screenshot_path, processing_time_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    analysis.frame_timestamp,
                    analysis.camera_id,
                    det.threat_level.value,
                    det.weapon_class.value,
                    det.confidence,
                    json.dumps(det.object_bbox),
                    det.reasoning,
                    screenshot_path,
                    analysis.processing_time_ms
                ))
                
                conn.commit()
                conn.close()
    
    def _create_app(self) -> FastAPI:
        """Создание FastAPI приложения"""
        
        @asynccontextmanager
        async def lifespan(app: FastAPI):
            # Startup
            print("[WebNode] Запуск...")
            
            # Сохраняем event loop для вызовов из других потоков
            self._loop = asyncio.get_event_loop()
            self._loop_ready.set()
            
            # Запускаем RTSP захват
            self.capture.start()
            
            # Ждем первого кадра (макс 30 сек)
            print("[WebNode] Ожидание первого кадра от камеры...")
            import time
            start = time.time()
            while self.capture.get_latest_frame() is None and time.time() - start < 30:
                await asyncio.sleep(0.1)
            
            if self.capture.get_latest_frame() is None:
                print("[WARNING] Не удалось получить кадр от камеры за 30 сек!")
                print("[WARNING] Проверьте RTSP URL и доступность камеры")
            else:
                print("[WebNode] ✅ Камера подключена, кадры получены")
            
            # Инициализируем подключение к vLLM
            asyncio.create_task(self.vllm_client.initialize())
            
            # Запускаем бродкастер треков
            asyncio.create_task(self._track_broadcaster())
            
            print(f"[WebNode] Сервер запущен на {self.config.host}:{self.config.http_port}")
            yield
            
            # Shutdown
            print("[WebNode] Остановка...")
            self.capture.stop()
            await self.vllm_client.close()
        
        app = FastAPI(
            title="Cognitive Sentry - Web Node",
            description="RTSP Capture + Motion Detection + Web UI",
            version="0.1.0",
            lifespan=lifespan
        )
        
        # CORS
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        
        # Health check
        @app.get("/health")
        async def health():
            return {
                "status": "healthy",
                "ai_online": self.ai_online,
                "capture_running": self.capture.is_running,
                "connections": len(self.browser_connections),
                "timestamp": datetime.utcnow().isoformat()
            }
        
        # MJPEG Stream
        @app.get("/stream.mjpg")
        async def mjpeg_stream():
            """MJPEG поток с оверлеями"""
            async def generate():
                while True:
                    # Получаем кадр с оверлеями
                    frame = await self._get_frame_with_overlays()
                    if frame:
                        yield (
                            b'--frame\r\n'
                            b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n'
                        )
                    await asyncio.sleep(1 / self.config.stream_fps)
            
            return StreamingResponse(
                generate(),
                media_type="multipart/x-mixed-replace; boundary=frame"
            )
        
        # Snapshot
        @app.get("/snapshot.jpg")
        async def snapshot():
            """Текущий кадр"""
            frame = await self._get_frame_with_overlays()
            if frame:
                return StreamingResponse(
                    io.BytesIO(frame),
                    media_type="image/jpeg"
                )
            return {"error": "No frame available"}
        
        # API: Получение истории детекций (для таймлайна)
        @app.get("/api/detections")
        async def get_detections(
            start: Optional[str] = None,
            end: Optional[str] = None,
            threat_level: Optional[str] = None,
            limit: int = 100
        ):
            """Получение истории детекций"""
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            query = "SELECT * FROM detections WHERE 1=1"
            params = []
            
            if start:
                query += " AND timestamp >= ?"
                params.append(start)
            if end:
                query += " AND timestamp <= ?"
                params.append(end)
            if threat_level:
                query += " AND threat_level = ?"
                params.append(threat_level)
            
            query += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            conn.close()
            
            return [dict(row) for row in rows]
        
        # API: Статус системы
        @app.get("/api/status")
        async def api_status():
            return {
                "ai_online": self.ai_online,
                "capture_running": self.capture.is_running,
                "active_tracks": len(self.tracker.get_current_tracks()),
                "browser_connections": len(self.browser_connections),
                "detection_history_count": len(self.detection_history)
            }
        
        # API: Получить настройки
        @app.get("/api/settings")
        async def get_detection_settings():
            """Получить текущие настройки детекции"""
            return get_settings().to_dict()
        
        # API: Обновить настройки
        @app.post("/api/settings")
        async def update_detection_settings(data: dict):
            """Обновить настройки детекции"""
            print(f"[API] Получены настройки: {data}")
            try:
                update_settings(**data)
                settings = get_settings()
                
                # Обновить motion threshold в детекторе если он изменился
                if 'motion_threshold' in data and self.capture and self.capture.motion_detector:
                    new_threshold = float(data['motion_threshold'])
                    self.capture.motion_detector.threshold = new_threshold
                    print(f"[API] Motion threshold обновлен: {new_threshold}")
                
                # Логируем JPEG quality
                if 'jpeg_quality' in data:
                    print(f"[API] JPEG quality обновлен: {data['jpeg_quality']}%")
                
                print(f"[API] Сохранено. Новый промпт: {settings.detection_prompt[:50]}...")
                return {"status": "ok", "settings": settings.to_dict()}
            except Exception as e:
                print(f"[API] Ошибка: {e}")
                return {"status": "error", "error": str(e)}
        
        # API: Получить логи VLM
        @app.get("/api/vlm-logs")
        async def get_vlm_logs(limit: int = 10):
            """Получить логи VLM запросов и ответов"""
            return get_vlm_logger().get_logs(limit)
        
        # WebSocket для браузеров
        @app.websocket("/ws")
        async def browser_websocket(websocket: WebSocket):
            await websocket.accept()
            self.browser_connections.add(websocket)
            print(f"[WebNode] Браузер подключен. Всего: {len(self.browser_connections)}")
            
            try:
                # Отправляем текущий статус
                await websocket.send_json({
                    "type": "status",
                    "payload": {
                        "ai_online": self.ai_online,
                        "message": "Connected to Cognitive Sentry"
                    }
                })
                
                while True:
                    # Получаем сообщения от браузера
                    data = await websocket.receive_json()
                    await self._handle_browser_message(websocket, data)
                    
            except WebSocketDisconnect:
                self.browser_connections.discard(websocket)
                print(f"[WebNode] Браузер отключен. Осталось: {len(self.browser_connections)}")
            except Exception as e:
                print(f"[WebNode] Ошибка WebSocket: {e}")
                self.browser_connections.discard(websocket)
        
        # Главная страница
        @app.get("/", response_class=HTMLResponse)
        async def index():
            return self._get_html_interface()
        
        return app
    
    async def _get_frame_with_overlays(self) -> Optional[bytes]:
        """Получение кадра с оверлеями (bbox)"""
        frame_bytes = self.capture.get_latest_frame()
        if not frame_bytes:
            return None
        
        # Декодируем JPEG
        nparr = np.frombuffer(frame_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if frame is None:
            return frame_bytes
        
        h, w = frame.shape[:2]
        
        # Рисуем детекции из последнего анализа
        if hasattr(self, '_last_detections') and self._last_detections:
            for i, det in enumerate(self._last_detections):
                try:
                    bbox = det.get('object_bbox', [0, 0, 0, 0])
                    x1, y1, x2, y2 = bbox
                    
                    # Конвертируем нормализованные координаты в пиксели
                    if x2 <= 1.0:
                        px1, py1 = int(x1 * w), int(y1 * h)
                        px2, py2 = int(x2 * w), int(y2 * h)
                    else:
                        px1, py1, px2, py2 = int(x1), int(y1), int(x2), int(y2)
                    
                    # Цвет по уровню угрозы
                    threat = det.get('threat_level', 'none')
                    colors = {
                        'critical': (0, 0, 255),    # Красный
                        'high': (0, 165, 255),      # Оранжевый  
                        'low': (0, 255, 255),       # Желтый
                        'none': (0, 255, 0)         # Зеленый
                    }
                    color = colors.get(threat, (0, 255, 0))
                    
                    # Рисуем bbox
                    cv2.rectangle(frame, (px1, py1), (px2, py2), color, 2)
                    
                    # Подпись с номером и confidence
                    conf = det.get('confidence', 0)
                    label = f"#{i+1} {conf:.0%}"
                    cv2.putText(frame, label, (px1, py1 - 5),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
                    
                except Exception as e:
                    continue
        
        # Индикатор AI статуса
        if not self.ai_online:
            cv2.putText(frame, "AI OFFLINE", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        
        # Кодируем обратно в JPEG
        _, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        return jpeg.tobytes()
    
    def _draw_track_overlay(self, frame: np.ndarray, track: TrackedObject) -> np.ndarray:
        """Рисование оверлея для трека"""
        h, w = frame.shape[:2]
        
        # Конвертируем нормализованные координаты в пиксели
        x1, y1, x2, y2 = track.bbox
        
        # Если координаты нормализованы (0-1 или 0-1000)
        if x2 <= 1.0:
            x1, y1, x2, y2 = int(x1 * w), int(y1 * h), int(x2 * w), int(y2 * h)
        elif x2 <= 1000:
            x1, y1, x2, y2 = int(x1 * w / 1000), int(y1 * h / 1000), int(x2 * w / 1000), int(y2 * h / 1000)
        else:
            x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        
        # Цвет по уровню угрозы
        color_map = {
            ThreatLevel.CRITICAL: (0, 0, 255),    # Красный
            ThreatLevel.HIGH: (0, 165, 255),      # Оранжевый
            ThreatLevel.LOW: (0, 255, 255),       # Желтый
            ThreatLevel.NONE: (128, 128, 128)     # Серый
        }
        color = color_map.get(track.threat_level, (128, 128, 128))
        
        # Применяем fade alpha
        if track.fade_alpha < 1.0:
            overlay = frame.copy()
            cv2.rectangle(overlay, (x1, y1), (x2, y2), color, 2)
            cv2.addWeighted(overlay, track.fade_alpha, frame, 1 - track.fade_alpha, 0, frame)
        else:
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        
        # Подпись
        label = f"ID:{track.track_id} {track.weapon_class} {track.confidence:.2f}"
        cv2.putText(frame, label, (x1, y1 - 10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        
        return frame
    
    async def _handle_browser_message(self, websocket: WebSocket, data: dict):
        """Обработка сообщений от браузера"""
        msg_type = data.get("type")
        payload = data.get("payload", {})
        
        if msg_type == "query":
            # Интерактивный запрос
            await self._handle_query(websocket, payload)
        
        elif msg_type == "get_detections":
            # Запрос истории детекций
            detections = await self._get_detection_history(
                start=payload.get("start"),
                end=payload.get("end"),
                threat_level=payload.get("threat_level")
            )
            await websocket.send_json({
                "type": "detections_history",
                "payload": detections
            })
    
    async def _handle_query(self, websocket: WebSocket, payload: dict):
        """Обработка интерактивного запроса"""
        # Получаем текущий кадр
        frame_bytes = self.capture.get_latest_frame()
        if not frame_bytes:
            await websocket.send_json({
                "type": "query_error",
                "payload": {"message": "No frame available"}
            })
            return
        
        # Обрезаем область вокруг точки клика
        x, y = payload.get("x", 0), payload.get("y", 0)
        query = payload.get("query", "What is this?")
        
        nparr = np.frombuffer(frame_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        h, w = frame.shape[:2]
        
        # Crop 200x200 вокруг точки
        crop_size = 200
        x1 = max(0, x - crop_size // 2)
        y1 = max(0, y - crop_size // 2)
        x2 = min(w, x1 + crop_size)
        y2 = min(h, y1 + crop_size)
        
        crop = frame[y1:y2, x1:x2]
        _, buffer = cv2.imencode('.jpg', crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
        crop_base64 = base64.b64encode(buffer).decode()
        
        # Отправляем на vLLM
        try:
            response = await self.vllm_client.send_query(
                image_base64=crop_base64,
                query=query,
                click_coordinates=(x, y)
            )
            await websocket.send_json({
                "type": "query_response",
                "payload": {
                    "query": query,
                    "response": response,
                    "click_coordinates": {"x": x, "y": y}
                }
            })
        except Exception as e:
            await websocket.send_json({
                "type": "query_error",
                "payload": {"message": f"vLLM error: {str(e)}"}
            })
    
    def _on_keyframe(self, event: MotionEvent, context: list):
        """Callback при ключевом кадре (отправка на vLLM)"""
        print(f"[WebNode] 📸 Motion detected (score: {event.motion_score:.4f}), отправка на vLLM...")
        
        # Уведомляем браузеры о начале анализа
        self._safe_broadcast({
            "type": "status",
            "payload": {"processing": True}
        })
        
        # Ждем пока loop будет готов (макс 5 сек)
        if not self._loop_ready.wait(timeout=5.0):
            print("[WebNode] ⚠️ Event loop не готов, пропуск кадра")
            return
        
        if not self._loop:
            print("[WebNode] ⚠️ Loop is None")
            return
        
        # Конвертируем кадр в base64 с настраиваемым качеством
        settings = get_settings()
        jpeg_quality = getattr(settings, 'jpeg_quality', 95)
        h, w = event.frame.shape[:2]
        _, buffer = cv2.imencode('.jpg', event.frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        image_base64 = base64.b64encode(buffer).decode()
        print(f"[WebNode] 📤 Кадр {w}x{h}, JPEG качество: {jpeg_quality}%, размер: {len(image_base64)//1024}KB")
        
        # Отправляем в очередь на обработку (безопасно из другого потока)
        try:
            future = asyncio.run_coroutine_threadsafe(
                self.vllm_client.submit_frame(
                    camera_id="cam_01",
                    timestamp=event.timestamp,
                    image_base64=image_base64,
                    context=context
                ),
                self._loop
            )
            print(f"[WebNode] ✅ Кадр поставлен в очередь")
        except Exception as e:
            print(f"[WebNode] ❌ Ошибка отправки кадра: {e}")
    
    def _on_motion(self, event: MotionEvent):
        """Callback при детекции движения"""
        # Уведомляем браузеры (безопасно из другого потока)
        self._safe_broadcast({
            "type": "motion_detected",
            "payload": {
                "timestamp": event.timestamp,
                "score": event.motion_score
            }
        })
    
    def _on_analysis_result(self, payload: dict):
        """Callback при получении результата анализа"""
        print(f"[WebNode] 📊 _on_analysis_result вызван, detections: {len(payload.get('detections', []))}")
        self.ai_online = True
        
        try:
            analysis = FrameAnalysis.from_dict(payload)
            
            # Обновляем трекер
            self.tracker.update_from_vlm(analysis)
            
            # Сохраняем в БД (если высокий уровень угрозы)
            self._save_detection(analysis)
            
            # Добавляем в историю для таймлайна
            self.detection_history.append({
                "timestamp": analysis.frame_timestamp,
                "threat_level": max(
                    (d.threat_level.value for d in analysis.detections),
                    default="none"
                ),
                "detections_count": len(analysis.detections)
            })
            
            # Ограничиваем историю
            if len(self.detection_history) > 1000:
                self.detection_history = self.detection_history[-1000:]
            
            # Сохраняем детекции для отрисовки в MJPEG
            self._last_detections = [d.to_dict() for d in analysis.detections]
            
            # Уведомляем браузеры
            print(f"[WebNode] 📤 Отправка в браузер: {len(analysis.detections)} детекций")
            for i, det in enumerate(analysis.detections[:3]):  # Показываем первые 3
                print(f"  [{i}] bbox={det.object_bbox}, conf={det.confidence:.2f}")
            
            self._safe_broadcast({
                "type": "analysis_result",
                "payload": payload
            })
            
        except Exception as e:
            print(f"[WebNode] Ошибка обработки результата: {e}")
    
    def _on_query_response(self, payload: dict):
        """Callback при получении ответа на запрос"""
        self._safe_broadcast({
            "type": "query_response",
            "payload": payload
        })
    
    def _on_inference_error(self, payload: dict):
        """Callback при ошибке Inference Node"""
        print(f"[WebNode] Ошибка Inference Node: {payload}")
        self._safe_broadcast({
            "type": "ai_error",
            "payload": payload
        })
    
    def _safe_broadcast(self, message: dict):
        """Безопасная рассылка из любого потока"""
        # Ждем пока loop будет готов (макс 2 сек)
        if not self._loop_ready.wait(timeout=2.0):
            print(f"[WebNode] ⚠️ _safe_broadcast: loop не готов")
            return
        
        if self._loop and self._loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(
                    self._broadcast_to_browsers(message),
                    self._loop
                )
                print(f"[WebNode] 📤 Отправлено {message.get('type')} в {len(self.browser_connections)} браузеров")
            except Exception as e:
                print(f"[WebNode] ❌ Ошибка отправки: {e}")
        else:
            print(f"[WebNode] ⚠️ _safe_broadcast: loop не running")
    
    async def _broadcast_to_browsers(self, message: dict):
        """Рассылка сообщения всем браузерам"""
        disconnected = set()
        
        for ws in self.browser_connections:
            try:
                await ws.send_json(message)
            except Exception:
                disconnected.add(ws)
        
        # Удаляем отключенные
        self.browser_connections -= disconnected
    
    async def _track_broadcaster(self):
        """Периодическая отправка треков браузерам"""
        while True:
            if self.browser_connections:
                tracks = self.tracker.get_current_tracks()
                tracks_data = [
                    {
                        "track_id": t.track_id,
                        "bbox": t.bbox,
                        "threat_level": t.threat_level.value,
                        "weapon_class": t.weapon_class,
                        "confidence": t.confidence,
                        "fade_alpha": t.fade_alpha
                    }
                    for t in tracks
                ]
                
                await self._broadcast_to_browsers({
                    "type": "tracks_update",
                    "payload": {"tracks": tracks_data}
                })
            
            await asyncio.sleep(0.033)  # ~30 FPS
    
    def _get_html_interface(self) -> str:
        """HTML интерфейс"""
        return HTML_TEMPLATE

    def run(self):
        """Запуск сервера"""
        uvicorn.run(
            self.app,
            host=self.config.host,
            port=self.config.http_port,
            loop="asyncio"
        )


if __name__ == "__main__":
    from shared.config import load_config_from_env
    config = load_config_from_env().web_node
    server = WebNodeServer(config)
    server.run()
