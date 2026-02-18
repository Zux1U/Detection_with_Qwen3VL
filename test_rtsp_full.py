#!/usr/bin/env python3
"""
Тест RTSP с увеличенными таймаутами как в test_cam.py

Использование:
  export RTSP_URL="rtsp://admin:password@192.168.1.100:554/Streaming/Channels/102"
  python test_rtsp_full.py
"""
import subprocess
import sys
import time
import threading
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
print("RTSP Test - Полная версия как в test_cam.py")
print("="*60)

# Точно такие же параметры как в test_cam.py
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
print("\nЗапуск FFmpeg...")

proc = subprocess.Popen(
    cmd,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    bufsize=0,
    shell=False
)

print(f"FFmpeg PID: {proc.pid}")

# stderr reader как в test_cam.py
def stderr_reader():
    while proc and proc.poll() is not None:  # Баг в test_cam.py - проверяем is not None!
        try:
            line = proc.stderr.readline()
            if line:
                print(f"[FFmpeg] {line.decode('utf-8', errors='ignore').strip()}")
        except:
            break

stderr_thread = threading.Thread(target=stderr_reader, daemon=True)
stderr_thread.start()

print("\nЧтение кадров...")
frame_count = 0
start = time.time()

while time.time() - start < 30:  # 30 секунд как в test_cam.py
    if proc.poll() is not None:
        print(f"\n❌ FFmpeg завершился с кодом: {proc.returncode}")
        break
    
    # Читаем кадр
    buffer = bytearray()
    while len(buffer) < FRAME_SIZE:
        chunk = proc.stdout.read(min(FRAME_SIZE - len(buffer), 65536))
        if not chunk:
            print("Нет данных от FFmpeg")
            break
        buffer.extend(chunk)
    
    if len(buffer) == FRAME_SIZE:
        frame_count += 1
        if frame_count == 1:
            print(f"✅ Первый кадр получен! ({len(buffer)} bytes)")
        if frame_count % 10 == 0:
            print(f"[Capture] Получено {frame_count} кадров")
    else:
        time.sleep(0.01)

print(f"\n{'='*60}")
print(f"Всего получено кадров: {frame_count}")
if frame_count > 0:
    print("✅ Тест пройден!")
else:
    print("❌ Нет кадров")

proc.kill()
