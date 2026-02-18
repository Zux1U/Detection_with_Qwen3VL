# 🛡️ Cognitive Sentry

Система видеоаналитики на базе **Qwen3-30B-VL FP8** для когнитивного детектирования оружия в реальном времени.

## Архитектура (с vLLM Docker)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Cognitive Sentry                                │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────────┐        ┌──────────────────────────────────────┐   │
│  │  vLLM (Docker)      │        │  Web Node (Python)                   │   │
│  │  Порт: 8000         │        │  Порт: 8080                          │   │
│  │  ├─ Qwen3-30B-VL    │◄──────►│  ├─ RTSP Capture (FFmpeg)            │   │
│  │  ├─ FP8             │ HTTP   │  ├─ Motion Detection (MOG2)          │   │
│  │  └─ OpenAI API      │        │  ├─ Temporal Tracker (EMA)           │   │
│  └─────────────────────┘        │  ├─ vLLM HTTP Client                 │   │
│                                 │  ├─ Web UI (Canvas overlays)         │   │
│                                 │  └─ SQLite Logging                   │   │
│                                 └──────────────────┬───────────────────┘   │
│                                                    │                        │
└────────────────────────────────────────────────────┼────────────────────────┘
                                                     │
                          ┌──────────────────────────┼──────────────────┐
                          ▼                          ▼                  ▼
                ┌──────────────────┐     ┌──────────────────┐  ┌──────────────────┐
                │   IP Камера      │     │   Browser        │  │   SQLite DB      │
                │   RTSP поток     │     │   localhost:8080 │  │   detections.db  │
                └──────────────────┘     └──────────────────┘  └──────────────────┘
```

## Структура проекта

```
cognitive_sentry/
├── web_node/                   # Web Node (RTSP + Web UI)
│   ├── capture.py             # FFmpeg + Motion Detection
│   ├── tracker.py             # Temporal tracking + EMA
│   ├── vllm_client.py         # HTTP клиент для vLLM
│   └── server.py              # FastAPI + Web UI
│
├── shared/                     # Общие модули
│   ├── protocol.py            # Форматы данных
│   └── config.py              # Конфигурация
│
├── tests/                      # Тесты
├── .env                        # Конфигурация
├── run_web_node.py            # Запуск Web Node
└── requirements.txt
```

## Быстрый старт

### 1. Убедитесь что vLLM запущен

```bash
# Проверка что vLLM работает
curl http://localhost:8000/v1/models

# Должен вернуть список моделей с Qwen3-VL
```

### 2. Установка Web Node

```bash
cd rf_detr/cognitive_sentry

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Настройка

Файл `.env` уже создан с правильными настройками:

```env
# vLLM (запущен через Docker на порту 8000)
VLLM_API_URL=http://localhost:8000/v1

# Web Node (порт 8080, т.к. 8000 занят vLLM)
WEB_PORT=8080

# Камера (заполните свои данные)
RTSP_IP=192.168.1.100
RTSP_USER=admin
RTSP_PASS=your_password_here
RTSP_CHANNEL=102
```

### 4. Запуск

```bash
source venv/bin/activate
python3 run_web_node.py
```

### 5. Доступ

- **Web UI**: http://localhost:8080
- **MJPEG Stream**: http://localhost:8080/stream.mjpg
- **API Docs**: http://localhost:8080/docs

## Возможности

### 🔴 Real-time Detection
- Motion-triggered анализ (1.5с интервал)
- Grounding bbox от Qwen3-VL
- Temporal tracking с EMA сглаживанием

### 🎨 Визуализация
- Bounding boxes с цветовой кодировкой угроз
- Таймлайн событий
- Интерактивный Point-and-Ask режим
- Fade-out анимация для треков

### 🗄️ Логирование
- SQLite база с детекциями high/critical
- Автоматическая ротация (30 дней)
- Скриншоты событий

## API Endpoints

### Web Node

| Endpoint | Метод | Описание |
|----------|-------|----------|
| `/` | GET | Веб-интерфейс |
| `/stream.mjpg` | GET | MJPEG поток с оверлеями |
| `/snapshot.jpg` | GET | Текущий кадр |
| `/api/detections` | GET | История детекций |
| `/api/status` | GET | Статус системы |
| `/ws` | WebSocket | Real-time обновления |

### vLLM (уже запущен)

| Endpoint | Описание |
|----------|----------|
| `POST /v1/chat/completions` | Основной endpoint |
| `GET /v1/models` | Список моделей |
| `GET /health` | Health check |

## Формат детекции

```json
{
  "frame_timestamp": "2026-02-17T07:45:30.123456",
  "camera_id": "cam_01",
  "detections": [
    {
      "object_bbox": [0.15, 0.25, 0.45, 0.65],
      "hand_contact_bbox": [0.40, 0.55, 0.45, 0.65],
      "weapon_class": "firearm",
      "grip_type": "combat_grip",
      "hand": "right",
      "threat_level": "critical",
      "confidence": 0.94,
      "reasoning": "Finger on trigger guard, aggressive stance"
    }
  ],
  "processing_time_ms": 1250.5
}
```

## Цветовая кодировка

| Уровень | Цвет | Описание |
|---------|------|----------|
| `critical` | 🔴 Красный | Немедленная угроза |
| `high` | 🟠 Оранжевый | Высокий риск |
| `low` | 🟡 Желтый | Потенциальный риск |
| `none` | ⚪ Серый | Нет угрозы |

## Отказоустойчивость

- **vLLM Offline**: Видео продолжает транслироваться без AI
- **Auto-reconnect**: Переподключение к vLLM при сбоях
- **Queue Management**: FIFO с сбросом устаревших кадров
- **Retry Logic**: 3 попытки HTTP запросов

## Тестирование

```bash
# Тесты протокола
python3 tests/test_protocol.py

# Тесты трекера
python3 tests/test_tracker.py
```

## Troubleshooting

### "Port 8080 already in use"
```bash
# Изменить порт в .env
WEB_PORT=8081
```

### "Cannot connect to vLLM"
```bash
# Проверить Docker
docker ps | grep vllm

# Проверить API
curl http://localhost:8000/v1/models
```

### "RTSP connection failed"
```bash
# Проверить камеру
ffplay rtsp://admin:password@192.168.1.100:554/Streaming/Channels/102
```

## Производительность

| Метрика | Целевое значение |
|---------|-----------------|
| Задержка видео | < 500 мс |
| Время инференса | 1-3 сек на кадр |
| Частота анализа | 1 кадр / 1.5 сек (при движении) |
| Пропуск кадров | > 90% (без движения) |

## Лицензия

MIT License
