#!/usr/bin/env python3
"""
Запуск Web Node (RTSP + Web UI)
"""
import sys
import os

# Добавляем parent directory в path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from web_node.server import WebNodeServer
from shared.config import load_config_from_env


def main():
    print("="*60)
    print("Cognitive Sentry - Web Node")
    print("="*60)
    
    config = load_config_from_env().web_node
    
    # RTSP URL
    rtsp_url = config.rtsp_url
    if not rtsp_url and config.rtsp_ip:
        if config.rtsp_username and config.rtsp_password:
            rtsp_url = f"rtsp://{config.rtsp_username}:{config.rtsp_password}@{config.rtsp_ip}:554/Streaming/Channels/{config.rtsp_channel}"
        else:
            rtsp_url = f"rtsp://{config.rtsp_ip}:554/Streaming/Channels/{config.rtsp_channel}"
    
    print(f"\nКонфигурация:")
    print(f"  RTSP URL: {rtsp_url}")
    print(f"  Разрешение: {config.stream_resolution}")
    print(f"  Motion Threshold: {config.motion_threshold}")
    print(f"  Web UI: http://{config.host}:{config.http_port}")
    print(f"  vLLM API: {config.vllm_api_url}")
    print(f"  vLLM Model: {config.vllm_model.split('/')[-1]}")
    print()
    
    server = WebNodeServer(config)
    server.run()


if __name__ == "__main__":
    main()
