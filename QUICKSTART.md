# 🚀 Быстрый старт Cognitive Sentry

## Архитектура с vLLM (Docker)

```
┌─────────────────────────────────────────────────────────────────┐
│                      Твоя машина                                 │
│                                                                  │
│  ┌─────────────────────┐      ┌─────────────────────────────┐   │
│  │  vLLM (Docker)      │      │  Web Node (Python)          │   │
│  │  Порт: 8000         │      │  Порт: 8080                 │   │
│  │  - Qwen3-30B-VL     │◄────►│  - RTSP Capture             │   │
│  │  - FP8              │      │  - Motion Detection         │   │
│  │  - v1 API           │      │  - Web UI                   │   │
│  └─────────────────────┘      └──────────┬──────────────────┘   │
│                                          │                      │
└──────────────────────────────────────────┼──────────────────────┘
                                           │
                              ┌────────────┴────────────┐
                              ▼                         ▼
                    ┌──────────────────┐     ┌──────────────────┐
                    │   IP Камера      │     │   Браузер        │
                    │   RTSP поток     │     │   localhost:8080 │
                    └──────────────────┘     └──────────────────┘
```

## 1. Установка зависимостей

```bash
cd rf_detr/cognitive_sentry

# Только для Web Node (vLLM уже запущен в Docker!)
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 2. Проверка что vLLM запущен

```bash
# Должен вернуть список моделей
curl http://localhost:8000/v1/models
```

## 3. Запуск Web Node

```bash
# .env уже настроен на порт 8080 и vLLM на порту 8000
source venv/bin/activate
python3 run_web_node.py
```

## 4. Доступ к интерфейсу

- **Web UI**: http://localhost:8080
- **vLLM API**: http://localhost:8000
- **MJPEG Stream**: http://localhost:8080/stream.mjpg

## 5. Конфигурация

Все настройки в файле `.env`:

```env
# vLLM (уже запущен через Docker)
VLLM_API_URL=http://localhost:8000/v1

# Web Node (порт 8080, т.к. 8000 занят vLLM)
WEB_PORT=8080

# Камера
RTSP_IP=192.168.1.100
RTSP_USER=admin
RTSP_PASS=your_password_here
RTSP_CHANNEL=102
```

## Troubleshooting

### "Port 8080 already in use"
```bash
# Найти процесс
sudo lsof -i :8080

# Или изменить порт в .env
WEB_PORT=8081
```

### "vLLM connection refused"
```bash
# Проверить что vLLM запущен
docker ps | grep vllm

# Проверить доступность API
curl http://localhost:8000/v1/models
```

### "RTSP timeout"
```bash
# Проверить камеру
ffplay rtsp://admin:password@192.168.1.100:554/Streaming/Channels/102
```

## API Endpoints

| Endpoint | Описание |
|----------|----------|
| `http://localhost:8080/` | Веб-интерфейс |
| `http://localhost:8080/stream.mjpg` | MJPEG поток |
| `http://localhost:8080/api/detections` | История детекций |
| `http://localhost:8000/v1/chat/completions` | vLLM API |

## Готово! 🎉

Открой http://localhost:8080 в браузере.
