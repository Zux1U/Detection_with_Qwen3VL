#!/usr/bin/env python3
"""
Универсальный запуск Cognitive Sentry
Запускает Inference Node и/или Web Node в зависимости от аргументов
"""
import sys
import os
import argparse
import subprocess
import signal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def run_inference_node():
    """Запуск Inference Node"""
    print("\n" + "="*60)
    print("🚀 Запуск Inference Node (Qwen3-30B-VL)")
    print("="*60 + "\n")
    
    from inference_node.api_server import InferenceNodeServer
    from shared.config import load_config_from_env
    
    config = load_config_from_env().inference_node
    server = InferenceNodeServer(config)
    server.run()


def run_web_node():
    """Запуск Web Node"""
    print("\n" + "="*60)
    print("🌐 Запуск Web Node (RTSP + Web UI)")
    print("="*60 + "\n")
    
    from web_node.server import WebNodeServer
    from shared.config import load_config_from_env
    
    config = load_config_from_env().web_node
    server = WebNodeServer(config)
    server.run()


def main():
    parser = argparse.ArgumentParser(
        description="Cognitive Sentry - Video Analytics System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  # Запуск Inference Node (требуется GPU)
  python run_all.py --inference
  
  # Запуск Web Node
  python run_all.py --web
  
  # Запуск обоих (на одной машине)
  python run_all.py --all
  
  # Запуск с кастомным конфигом
  python run_all.py --web --config /path/to/config.env
        """
    )
    
    parser.add_argument(
        "--inference",
        action="store_true",
        help="Запуск Inference Node (GPU сервер с Qwen3-VL)"
    )
    
    parser.add_argument(
        "--web",
        action="store_true",
        help="Запуск Web Node (RTSP + Web UI)"
    )
    
    parser.add_argument(
        "--all",
        action="store_true",
        help="Запуск обоих узлов (Inference + Web)"
    )
    
    parser.add_argument(
        "--config",
        type=str,
        help="Путь к конфигурационному файлу .env"
    )
    
    args = parser.parse_args()
    
    # Если не указано ничего - показываем help
    if not any([args.inference, args.web, args.all]):
        parser.print_help()
        sys.exit(0)
    
    # Загружаем конфиг если указан
    if args.config:
        os.environ["CONFIG_PATH"] = args.config
    
    # Запускаем нужные узлы
    if args.all:
        # Запускаем оба в отдельных процессах
        print("Запуск Inference Node и Web Node...")
        
        inference_proc = subprocess.Popen([sys.executable, __file__, "--inference"])
        web_proc = subprocess.Popen([sys.executable, __file__, "--web"])
        
        def signal_handler(sig, frame):
            print("\n\n⚠️  Получен сигнал завершения...")
            inference_proc.terminate()
            web_proc.terminate()
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        # Ждем завершения
        try:
            inference_proc.wait()
            web_proc.wait()
        except KeyboardInterrupt:
            pass
    
    elif args.inference:
        run_inference_node()
    
    elif args.web:
        run_web_node()


if __name__ == "__main__":
    main()
