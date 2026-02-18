"""
WebSocket клиент для связи с Inference Node
"""
import asyncio
import json
import time
from typing import Optional, Callable
import websockets
from websockets.exceptions import ConnectionClosed

from shared.protocol import WebSocketMessage, MessageType


class InferenceNodeClient:
    """Клиент для подключения к Inference Node"""
    
    def __init__(
        self,
        ws_url: str,
        on_analysis_result: Optional[Callable] = None,
        on_query_response: Optional[Callable] = None,
        on_error: Optional[Callable] = None,
        reconnect_interval: float = 5.0
    ):
        self.ws_url = ws_url
        self.on_analysis_result = on_analysis_result
        self.on_query_response = on_query_response
        self.on_error = on_error
        self.reconnect_interval = reconnect_interval
        
        self.websocket: Optional[websockets.WebSocketClientProtocol] = None
        self.is_connected = False
        self._stop_event = asyncio.Event()
        self._ping_task: Optional[asyncio.Task] = None
        self._receive_task: Optional[asyncio.Task] = None
        
    async def connect(self):
        """Подключение к Inference Node"""
        while not self._stop_event.is_set():
            try:
                print(f"[WS Client] Подключение к {self.ws_url}...")
                self.websocket = await websockets.connect(self.ws_url)
                self.is_connected = True
                print("[WS Client] Подключено к Inference Node")
                
                # Запускаем задачи
                self._ping_task = asyncio.create_task(self._ping_loop())
                self._receive_task = asyncio.create_task(self._receive_loop())
                
                # Ждем завершения
                await self._receive_task
                
            except Exception as e:
                print(f"[WS Client] Ошибка подключения: {e}")
                self.is_connected = False
                
            if not self._stop_event.is_set():
                print(f"[WS Client] Переподключение через {self.reconnect_interval}с...")
                await asyncio.sleep(self.reconnect_interval)
    
    async def disconnect(self):
        """Отключение"""
        self._stop_event.set()
        
        if self._ping_task:
            self._ping_task.cancel()
        if self._receive_task:
            self._receive_task.cancel()
        
        if self.websocket:
            await self.websocket.close()
        
        self.is_connected = False
    
    async def _ping_loop(self):
        """Цикл отправки ping"""
        try:
            while not self._stop_event.is_set() and self.is_connected:
                await self.send_ping()
                await asyncio.sleep(10)  # Ping каждые 10 секунд
        except asyncio.CancelledError:
            pass
    
    async def _receive_loop(self):
        """Цикл получения сообщений"""
        try:
            async for message in self.websocket:
                try:
                    await self._handle_message(message)
                except Exception as e:
                    print(f"[WS Client] Ошибка обработки сообщения: {e}")
        except ConnectionClosed:
            print("[WS Client] Соединение закрыто")
            self.is_connected = False
        except asyncio.CancelledError:
            pass
    
    async def _handle_message(self, message: str):
        """Обработка входящего сообщения"""
        try:
            data = json.loads(message)
            msg_type = data.get("type")
            payload = data.get("payload", {})
            
            if msg_type == MessageType.ANALYSIS_RESULT.value:
                if self.on_analysis_result:
                    self.on_analysis_result(payload)
            
            elif msg_type == MessageType.QUERY_RESPONSE.value:
                if self.on_query_response:
                    self.on_query_response(payload)
            
            elif msg_type == MessageType.ERROR.value:
                print(f"[WS Client] Ошибка от Inference Node: {payload}")
                if self.on_error:
                    self.on_error(payload)
            
            elif msg_type == MessageType.PONG.value:
                pass  # Pong получен
            
        except json.JSONDecodeError:
            print(f"[WS Client] Невалидный JSON: {message}")
    
    async def send_keyframe(self, camera_id: str, timestamp: str, 
                           image_base64: str, context: list = None):
        """Отправка ключевого кадра на анализ"""
        if not self.is_connected or not self.websocket:
            return False
        
        message = WebSocketMessage(
            msg_type=MessageType.KEYFRAME_FOR_ANALYSIS,
            payload={
                "camera_id": camera_id,
                "timestamp": timestamp,
                "image_base64": image_base64,
                "previous_context": context or []
            }
        )
        
        try:
            await self.websocket.send(message.to_json())
            return True
        except Exception as e:
            print(f"[WS Client] Ошибка отправки: {e}")
            self.is_connected = False
            return False
    
    async def send_query(self, camera_id: str, timestamp: str,
                        query: str, crop_base64: str, 
                        click_coordinates: tuple = None):
        """Отправка интерактивного запроса"""
        if not self.is_connected or not self.websocket:
            return False
        
        message = WebSocketMessage(
            msg_type=MessageType.QUERY_REQUEST,
            payload={
                "camera_id": camera_id,
                "timestamp": timestamp,
                "query": query,
                "crop_base64": crop_base64,
                "click_coordinates": click_coordinates
            }
        )
        
        try:
            await self.websocket.send(message.to_json())
            return True
        except Exception as e:
            print(f"[WS Client] Ошибка отправки запроса: {e}")
            self.is_connected = False
            return False
    
    async def send_ping(self):
        """Отправка ping"""
        if self.is_connected and self.websocket:
            try:
                message = WebSocketMessage(
                    msg_type=MessageType.PING,
                    payload={}
                )
                await self.websocket.send(message.to_json())
            except Exception as e:
                print(f"[WS Client] Ошибка ping: {e}")
                self.is_connected = False
