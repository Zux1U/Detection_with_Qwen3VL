"""
Конфигурация системы
"""
import os
from dataclasses import dataclass, field
from typing import List, Optional

# Загружаем .env файл если есть
def _load_dotenv(filepath='.env'):
    """Загрузка .env файла в переменные окружения"""
    try:
        with open(filepath) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip()
                    # Устанавливаем только если переменная еще не установлена
                    if key not in os.environ:
                        os.environ[key] = value
    except FileNotFoundError:
        pass

_load_dotenv()


@dataclass
class WebNodeConfig:
    """Конфигурация Web Node (RTSP + Web UI) - подключается к vLLM напрямую"""
    
    # vLLM API (уже запущен через Docker на порту 8000)
    vllm_api_url: str = "http://localhost:8000/v1"
    vllm_model: str = "/root/.cache/huggingface/hub/models--Qwen--Qwen3-VL-30B-A3B-Instruct-FP8/snapshots/d9748a51ae66354c4dad665aab2c71f26cf2c8cd"
    
    # HTTP/WebSocket сервер (порт 8081, т.к. 8000 занят vLLM, 8080 - OpenWebUI)
    host: str = "0.0.0.0"
    http_port: int = 8081
    
    # RTSP камеры
    rtsp_url: str = ""
    rtsp_username: str = ""
    rtsp_password: str = ""
    rtsp_ip: str = ""  # IP камеры, например: 192.168.1.100
    rtsp_channel: str = "102"
    
    # Потоковая передача
    stream_resolution: tuple = (640, 360)
    stream_fps: int = 25
    jpeg_quality: int = 75
    
    # Motion Detection
    motion_threshold: float = 0.01  # 1% пикселей (более чувствительно)
    motion_min_interval: float = 3.0  # секунды между анализами
    use_background_subtractor: bool = True
    
    # Кольцевой буфер
    buffer_seconds: int = 5
    
    # Трекинг
    tracking_max_age: int = 5  # секунд
    tracking_iou_threshold: float = 0.3
    
    # VLM инференс
    vlm_max_tokens: int = 1024
    vlm_temperature: float = 0.1
    
    # Логирование
    log_db_path: str = "detections.db"
    log_retention_days: int = 30


@dataclass
class SystemConfig:
    """Общая конфигурация системы"""
    web_node: WebNodeConfig = field(default_factory=WebNodeConfig)
    
    # Режим работы
    debug: bool = False
    log_level: str = "INFO"


def load_config_from_env() -> SystemConfig:
    """Загрузка конфигурации из переменных окружения"""
    config = SystemConfig()
    
    # vLLM
    if os.getenv("VLLM_API_URL"):
        config.web_node.vllm_api_url = os.getenv("VLLM_API_URL")
    if os.getenv("VLLM_MODEL"):
        config.web_node.vllm_model = os.getenv("VLLM_MODEL")
    
    # Web Node
    if os.getenv("WEB_PORT"):
        config.web_node.http_port = int(os.getenv("WEB_PORT"))
    if os.getenv("WEB_HOST"):
        config.web_node.host = os.getenv("WEB_HOST")
    if os.getenv("RTSP_URL"):
        config.web_node.rtsp_url = os.getenv("RTSP_URL")
    if os.getenv("RTSP_IP"):
        config.web_node.rtsp_ip = os.getenv("RTSP_IP")
    if os.getenv("RTSP_USER"):
        config.web_node.rtsp_username = os.getenv("RTSP_USER")
    if os.getenv("RTSP_PASS"):
        config.web_node.rtsp_password = os.getenv("RTSP_PASS")
    if os.getenv("RTSP_CHANNEL"):
        config.web_node.rtsp_channel = os.getenv("RTSP_CHANNEL")
    
    # Stream resolution
    if os.getenv("STREAM_WIDTH") and os.getenv("STREAM_HEIGHT"):
        w = int(os.getenv("STREAM_WIDTH"))
        h = int(os.getenv("STREAM_HEIGHT"))
        config.web_node.stream_resolution = (w, h)
    
    return config
