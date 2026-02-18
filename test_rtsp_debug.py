#!/usr/bin/env python3
"""
Детальная отладка RTSP с выводом FFmpeg лога
"""
import subprocess
import sys
import time
import os

# Читаем .env вручную
def load_env(filepath='.env'):
    env = {}
    try:
        with open(filepath) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    env[key.strip()] = value.strip()
    except FileNotFoundError:
        pass
    return env

env_vars = load_env()

# Варианты пароля для тестирования (берем из .env)
env_pass = env_vars.get('RTSP_PASS', 'NOT_FOUND')
passwords_to_test = [
    ("From .env", env_pass),
]

# Если в .env пароль с @, также тестируем с %40
if env_pass != 'NOT_FOUND' and '@' in env_pass and '%40' not in env_pass:
    passwords_to_test.append(("With %40 encoding", env_pass.replace('@', '%40')))

RTSP_IP = env_vars.get('RTSP_IP', '')
RTSP_USER = env_vars.get('RTSP_USER', 'admin')
RTSP_CHANNEL = env_vars.get('RTSP_CHANNEL', '102')

WIDTH, HEIGHT = 640, 360
FRAME_SIZE = WIDTH * HEIGHT * 3

print("="*70)
print("RTSP Debug - Тестирование разных вариантов пароля")
print("="*70)
print(f"IP: {RTSP_IP}")
print(f"User: {RTSP_USER}")
print(f"Channel: {RTSP_CHANNEL}")
print()

for name, password in passwords_to_test:
    print(f"\n{'='*70}")
    print(f"Тест: {name}")
    print(f"Пароль: {password}")
    print(f"Длина пароля: {len(password)}")
    print(f"Байты пароля: {password.encode()}")
    print('='*70)
    
    rtsp_url = f"rtsp://{RTSP_USER}:{password}@{RTSP_IP}:554/Streaming/Channels/{RTSP_CHANNEL}"
    print(f"URL: {rtsp_url.replace(password, '***')}")
    
    cmd = [
        'ffmpeg',
        '-hide_banner',  # Скрыть баннер FFmpeg
        '-loglevel', 'warning',  # Только warnings и errors
        '-rtsp_transport', 'tcp',
        '-fflags', 'nobuffer',
        '-flags', 'low_delay',
        '-probesize', '32',
        '-analyzeduration', '0',
        '-max_delay', '500000',
        '-i', rtsp_url,
        '-pix_fmt', 'bgr24',
        '-vcodec', 'rawvideo',
        '-threads', '1',
        '-an', '-sn',
        '-f', 'rawvideo',
        'pipe:1'
    ]
    
    print(f"\nЗапуск FFmpeg...")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0
    )
    
    # Читаем stderr в отдельном потоке
    import threading
    stderr_lines = []
    
    def read_stderr():
        for line in proc.stderr:
            stderr_lines.append(line.decode('utf-8', errors='ignore'))
    
    stderr_thread = threading.Thread(target=read_stderr)
    stderr_thread.daemon = True
    stderr_thread.start()
    
    # Ждем кадры
    start = time.time()
    frame_count = 0
    success = False
    
    while time.time() - start < 5 and frame_count < 3:
        if proc.poll() is not None:
            break
        
        raw = proc.stdout.read(FRAME_SIZE)
        if raw and len(raw) == FRAME_SIZE:
            frame_count += 1
            print(f"  ✅ Кадр #{frame_count} получен ({len(raw)} bytes)")
            success = True
        else:
            time.sleep(0.05)
    
    proc.kill()
    stderr_thread.join(timeout=1)
    
    if success:
        print(f"\n✅ УСПЕХ! Вариант '{name}' работает!")
        print(f"Правильный пароль: '{password}'")
        break
    else:
        print(f"\n❌ Неудача. FFmpeg stderr:")
        for line in stderr_lines[-10:]:
            print(f"  > {line.strip()}")

print("\n" + "="*70)
print("Результаты:")
if success:
    print(f"Рабочий пароль: '{password}'")
    print(f"Используйте этот пароль в .env файле!")
else:
    print("Ни один вариант не сработал.")
    print("Проверьте:")
    print("  1. Доступность камеры (ping)")
    print("  2. Правильность IP и канала")
    print("  3. Камера включена и RTSP включен")
