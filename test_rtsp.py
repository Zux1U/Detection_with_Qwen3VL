#!/usr/bin/env python3
"""
Простой тест RTSP подключения без всей системы

Использование:
  export RTSP_URL="rtsp://admin:password@192.168.1.100:554/Streaming/Channels/102"
  python test_rtsp.py
"""
import subprocess
import sys
import time
import os

# Берем URL из переменной окружения или используем placeholder
RTSP_URL = os.getenv("RTSP_URL", "rtsp://admin:PASSWORD@IP_ADDRESS:554/Streaming/Channels/102")
WIDTH, HEIGHT = 640, 360
FRAME_SIZE = WIDTH * HEIGHT * 3

# Проверяем что URL настроен
if "PASSWORD" in RTSP_URL or "IP_ADDRESS" in RTSP_URL:
    print("="*60)
    print("❌ ОШИБКА: Не настроен RTSP_URL")
    print("="*60)
    print("\nУстановите переменную окружения:")
    print('  export RTSP_URL="rtsp://admin:password@192.168.1.100:554/Streaming/Channels/102"')
    print("\nИли создайте .env файл\n")
    sys.exit(1)

print("="*60)
print("RTSP Test - Простая проверка подключения")
print("="*60)
print(f"URL: {'***'.join(RTSP_URL.rsplit('@', 1))}")  # Скрываем часть URL
print(f"Resolution: {WIDTH}x{HEIGHT}")
print()

cmd = [
    'ffmpeg',
    '-rtsp_transport', 'tcp',
    '-fflags', 'nobuffer',
    '-flags', 'low_delay',
    '-probesize', '32',
    '-analyzeduration', '0',
    '-max_delay', '500000',
    '-i', RTSP_URL,
    '-pix_fmt', 'bgr24',
    '-vcodec', 'rawvideo',
    '-threads', '1',
    '-an', '-sn',
    '-f', 'rawvideo',
    'pipe:1'
]

print(f"Команда: {' '.join(cmd[:8])} ... {' '.join(cmd[-3:])}")
print()

print("Запуск FFmpeg...")
proc = subprocess.Popen(
    cmd,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    bufsize=0
)

print(f"FFmpeg PID: {proc.pid}")
print("Ожидание первого кадра (макс 10 сек)...")

start = time.time()
frame_count = 0

while time.time() - start < 10:
    # Проверяем что процесс жив
    if proc.poll() is not None:
        print(f"\n❌ FFmpeg завершился с кодом: {proc.returncode}")
        stderr = proc.stderr.read().decode('utf-8', errors='ignore')
        print("\nFFmpeg stderr:")
        print(stderr[-1000:] if len(stderr) > 1000 else stderr)
        sys.exit(1)
    
    # Читаем кадр
    raw = proc.stdout.read(FRAME_SIZE)
    if raw and len(raw) == FRAME_SIZE:
        frame_count += 1
        print(f"✅ Получен кадр #{frame_count} ({len(raw)} bytes)")
        if frame_count >= 5:
            print("\n✅ Тест пройден! Видеопоток работает.")
            proc.kill()
            sys.exit(0)
    else:
        time.sleep(0.1)

print("\n❌ Таймаут - не удалось получить кадры за 10 секунд")
proc.kill()
stderr = proc.stderr.read().decode('utf-8', errors='ignore')
print("\nFFmpeg stderr (последние 500 символов):")
print(stderr[-500:] if len(stderr) > 500 else stderr)
sys.exit(1)
