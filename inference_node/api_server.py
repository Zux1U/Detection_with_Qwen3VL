"""
API сервер и WebSocket для Inference Node
"""
import asyncio
import base64
import json
import time
from typing import Optional
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from shared.protocol import (
    FrameAnalysis, KeyframeRequest, QueryRequest, QueryResponse,
    WebSocketMessage, MessageType
)
from shared.config import InferenceNodeConfig
from .vlm_engine import VLMEngine


class AnalysisRequest(BaseModel):
    """HTTP запрос на анализ"""
    camera_id: str = "cam_01"
    image_base64: str
    timestamp: Optional[str] = None


class QueryAPIRequest(BaseModel):
    """HTTP запрос на запрос"""
    camera_id: str = "cam_01"
    query: str
    image_base64: str
    click_x: Optional[int] = None
    click_y: Optional[int] = None


class InferenceNodeServer:
    """Сервер Inference Node"""
    
    def __init__(self, config: InferenceNodeConfig):
        self.config = config
        self.vlm_engine = VLMEngine(config)
        self.app = self._create_app()
        self.processing_queue = asyncio.Queue(maxsize=config.max_queue_size)
        self.active_connections: list[WebSocket] = []
        self.temporal_memory: list[dict] = []  # Последние 5 анализов
        
    def _create_app(self) -> FastAPI:
        """Создание FastAPI приложения"""
        
        @asynccontextmanager
        async def lifespan(app: FastAPI):
            # Startup
            await self.vlm_engine.initialize()
            asyncio.create_task(self._queue_processor())
            print(f"[InferenceNode] Server started on {self.config.host}:{self.config.port}")
            yield
            # Shutdown
            print("[InferenceNode] Server shutting down...")
        
        app = FastAPI(
            title="Cognitive Sentry - Inference Node",
            description="VLM Inference API for Qwen3-30B-VL",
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
                "status": "healthy" if self.vlm_engine.is_ready() else "initializing",
                "model": self.config.model_path,
                "queue_size": self.processing_queue.qsize(),
                "timestamp": datetime.utcnow().isoformat()
            }
        
        # HTTP API для анализа кадра
        @app.post("/analyze", response_model=dict)
        async def analyze(request: AnalysisRequest, background_tasks: BackgroundTasks):
            """Синхронный анализ кадра через HTTP"""
            if not self.vlm_engine.is_ready():
                raise HTTPException(status_code=503, detail="Model not ready")
            
            keyframe_req = KeyframeRequest(
                camera_id=request.camera_id,
                timestamp=request.timestamp or datetime.utcnow().isoformat(),
                image_base64=request.image_base64,
                previous_context=self.temporal_memory[-5:] if self.temporal_memory else []
            )
            
            result = await self.vlm_engine.analyze_frame(keyframe_req)
            
            # Сохраняем в temporal memory
            self._update_temporal_memory(result)
            
            return result.to_dict()
        
        # HTTP API для интерактивного запроса
        @app.post("/query", response_model=dict)
        async def query(request: QueryAPIRequest):
            """Интерактивный запрос к модели"""
            if not self.vlm_engine.is_ready():
                raise HTTPException(status_code=503, detail="Model not ready")
            
            import io
            from PIL import Image
            
            # Декодируем изображение
            image_data = base64.b64decode(request.image_base64)
            image = Image.open(io.BytesIO(image_data))
            
            click_coords = None
            if request.click_x is not None and request.click_y is not None:
                click_coords = (request.click_x, request.click_y)
            
            start_time = time.time()
            response_text = await self.vlm_engine.answer_query(
                image, request.query, click_coords
            )
            processing_time = (time.time() - start_time) * 1000
            
            return QueryResponse(
                query=request.query,
                response=response_text,
                processing_time_ms=processing_time
            ).to_dict()
        
        # WebSocket endpoint
        @app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket):
            await websocket.accept()
            self.active_connections.append(websocket)
            print(f"[InferenceNode] WebSocket connected. Total: {len(self.active_connections)}")
            
            try:
                while True:
                    # Получаем сообщение
                    raw_message = await websocket.receive_text()
                    
                    try:
                        msg = WebSocketMessage.from_json(raw_message)
                    except Exception as e:
                        await websocket.send_json({
                            "type": "error",
                            "payload": {"message": f"Invalid message format: {e}"}
                        })
                        continue
                    
                    # Обработка сообщения
                    if msg.msg_type == MessageType.KEYFRAME_FOR_ANALYSIS:
                        await self._handle_keyframe_message(websocket, msg)
                    
                    elif msg.msg_type == MessageType.QUERY_REQUEST:
                        await self._handle_query_message(websocket, msg)
                    
                    elif msg.msg_type == MessageType.PING:
                        await websocket.send_json(
                            WebSocketMessage(
                                msg_type=MessageType.PONG,
                                payload={}
                            ).to_json()
                        )
                    
            except WebSocketDisconnect:
                self.active_connections.remove(websocket)
                print(f"[InferenceNode] WebSocket disconnected. Total: {len(self.active_connections)}")
            except Exception as e:
                print(f"[InferenceNode] WebSocket error: {e}")
                if websocket in self.active_connections:
                    self.active_connections.remove(websocket)
        
        # Status endpoint
        @app.get("/status")
        async def status():
            return {
                "model_loaded": self.vlm_engine.is_ready(),
                "queue_size": self.processing_queue.qsize(),
                "active_connections": len(self.active_connections),
                "temporal_memory_size": len(self.temporal_memory),
                "config": {
                    "max_queue_size": self.config.max_queue_size,
                    "processing_timeout": self.config.processing_timeout
                }
            }
        
        return app
    
    async def _handle_keyframe_message(self, websocket: WebSocket, msg: WebSocketMessage):
        """Обработка сообщения с ключевым кадром"""
        payload = msg.payload
        
        # Проверяем размер очереди
        if self.processing_queue.qsize() >= self.config.max_queue_size:
            # Сбрасываем устаревшие кадры
            try:
                while self.processing_queue.qsize() > self.config.max_queue_size - 2:
                    self.processing_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        
        # Добавляем в очередь
        await self.processing_queue.put({
            "websocket": websocket,
            "request": KeyframeRequest(
                camera_id=payload.get("camera_id", "unknown"),
                timestamp=payload.get("timestamp", datetime.utcnow().isoformat()),
                image_base64=payload["image_base64"],
                previous_context=payload.get("previous_context", [])
            )
        })
    
    async def _handle_query_message(self, websocket: WebSocket, msg: WebSocketMessage):
        """Обработка интерактивного запроса"""
        payload = msg.payload
        
        try:
            import io
            from PIL import Image
            
            image_data = base64.b64decode(payload["crop_base64"])
            image = Image.open(io.BytesIO(image_data))
            
            click_coords = payload.get("click_coordinates")
            
            start_time = time.time()
            response = await self.vlm_engine.answer_query(
                image, payload["query"], click_coords
            )
            processing_time = (time.time() - start_time) * 1000
            
            await websocket.send_json(
                WebSocketMessage(
                    msg_type=MessageType.QUERY_RESPONSE,
                    payload={
                        "query": payload["query"],
                        "response": response,
                        "processing_time_ms": processing_time
                    }
                ).to_json()
            )
            
        except Exception as e:
            await websocket.send_json(
                WebSocketMessage(
                    msg_type=MessageType.ERROR,
                    payload={"message": f"Query failed: {str(e)}"}
                ).to_json()
            )
    
    async def _queue_processor(self):
        """Обработчик очереди кадров"""
        print("[InferenceNode] Queue processor started")
        
        while True:
            try:
                item = await self.processing_queue.get()
                websocket = item["websocket"]
                request = item["request"]
                
                # Анализируем кадр
                try:
                    result = await asyncio.wait_for(
                        self.vlm_engine.analyze_frame(request),
                        timeout=self.config.processing_timeout
                    )
                    
                    # Сохраняем в temporal memory
                    self._update_temporal_memory(result)
                    
                    # Отправляем результат
                    if websocket in self.active_connections:
                        await websocket.send_json(
                            WebSocketMessage(
                                msg_type=MessageType.ANALYSIS_RESULT,
                                payload=result.to_dict()
                            ).to_json()
                        )
                        
                except asyncio.TimeoutError:
                    print(f"[InferenceNode] Processing timeout for frame {request.timestamp}")
                    if websocket in self.active_connections:
                        await websocket.send_json(
                            WebSocketMessage(
                                msg_type=MessageType.ERROR,
                                payload={"message": "Processing timeout", "timestamp": request.timestamp}
                            ).to_json()
                        )
                            
            except Exception as e:
                print(f"[InferenceNode] Queue processor error: {e}")
            
            # Небольшая задержка чтобы не нагружать CPU
            await asyncio.sleep(0.01)
    
    def _update_temporal_memory(self, result: FrameAnalysis):
        """Обновление временной памяти"""
        self.temporal_memory.append(result.to_dict())
        # Храним только последние 5 анализов
        if len(self.temporal_memory) > 5:
            self.temporal_memory = self.temporal_memory[-5:]
    
    def run(self):
        """Запуск сервера"""
        uvicorn.run(
            self.app,
            host=self.config.host,
            port=self.config.port,
            loop="asyncio"
        )


if __name__ == "__main__":
    from shared.config import load_config_from_env
    
    config = load_config_from_env().inference_node
    server = InferenceNodeServer(config)
    server.run()
