#!/usr/bin/env python3
"""
Запуск Inference Node (GPU сервер с Qwen3-VL)
"""
import sys
import os

# Добавляем parent directory в path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from inference_node.api_server import InferenceNodeServer
from shared.config import load_config_from_env


def main():
    print("="*60)
    print("Cognitive Sentry - Inference Node")
    print("="*60)
    
    config = load_config_from_env().inference_node
    
    print(f"\nКонфигурация:")
    print(f"  Модель: {config.model_path}")
    print(f"  API: http://{config.host}:{config.port}")
    print(f"  WebSocket: ws://{config.host}:{config.port}/ws")
    print(f"  Max Queue: {config.max_queue_size}")
    print(f"  Timeout: {config.processing_timeout}s")
    print()
    
    server = InferenceNodeServer(config)
    server.run()


if __name__ == "__main__":
    main()
