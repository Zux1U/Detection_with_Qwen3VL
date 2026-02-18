"""
RTSP-захват с FFmpeg + Motion Detection + Keyframe Extraction
"""
import subprocess
import threading
import queue
import base64
import io
import time
from typing import Optional, Callable, Tuple
from dataclasses import dataclass
from datetime import datetime
from collections import deque

import numpy as np
import cv2
from PIL import Image


@dataclass
class MotionEvent:
    """Событие движения"""
    timestamp: str
    frame: np.ndarray
    motion_score: float
    is_keyframe: bool = False


class MotionDetector:
    """Детектор движения на основе Background Subtractor MOG2"""
    
    def __init__(
        self, 
        threshold: float = 0.01,  # 1% пикселей для большей чувствительности
        min_interval: float = 3.0,  # Минимум 3 секунды между анализами
        history: int = 500,
        var_threshold: int = 16,
        detect_shadows: bool = False
    ):
        self.threshold = threshold  # 1% пикселей
        self.min_interval = min_interval
        self.last_trigger_time = 0
        
        self.bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=history,
            varThreshold=var_threshold,
            detectShadows=detect_shadows
        )
        
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        self.frame_count = 0
        
    def process(self, frame: np.ndarray) -> Tuple[bool, float]:
        """
        Обработка кадра
        Returns: (triggered, motion_score)
        """
        self.frame_count += 1
        
        # Пропускаем первые кадры для обучения модели
        if self.frame_count < 30:
            _ = self.bg_subtractor.apply(frame)
            return False, 0.0
        
        # Применяем background subtraction
        fg_mask = self.bg_subtractor.apply(frame)
        
        # Морфологические операции для уменьшения шума
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, self.kernel)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, self.kernel)
        
        # Считаем процент изменившихся пикселей
        motion_pixels = np.count_nonzero(fg_mask > 127)
        total_pixels = fg_mask.shape[0] * fg_mask.shape[1]
        motion_score = motion_pixels / total_pixels
        
        # Проверяем порог и интервал
        current_time = time.time()
        time_since_last = current_time - self.last_trigger_time
        
        triggered = motion_score > self.threshold and time_since_last > self.min_interval
        
        if triggered:
            self.last_trigger_time = current_time
        
        return triggered, motion_score


class RingBuffer:
    """Кольцевой буфер для хранения последних N секунд видео"""
    
    def __init__(self, max_seconds: int = 5, fps: int = 25):
        self.max_frames = max_seconds * fps
        self.buffer: deque = deque(maxlen=self.max_frames)
        self.timestamps: deque = deque(maxlen=self.max_frames)
        
    def add(self, frame: np.ndarray, timestamp: str):
        """Добавление кадра в буфер"""
        self.buffer.append(frame.copy())
        self.timestamps.append(timestamp)
    
    def get_context(self, count: int = 2) -> list:
        """Получение последних N кадров как контекст"""
        frames = list(self.buffer)[-count:] if len(self.buffer) >= count else list(self.buffer)
        timestamps = list(self.timestamps)[-count:] if len(self.timestamps) >= count else list(self.timestamps)
        
        context = []
        for frame, ts in zip(frames, timestamps):
            context.append({
                "timestamp": ts,
                "image_base64": self._frame_to_base64(frame)
            })
        return context
    
    def _frame_to_base64(self, frame: np.ndarray) -> str:
        """Конвертация кадра в base64"""
        _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return base64.b64encode(buffer).decode('utf-8')


class RTSPFramebufferCapture:
    """
    RTSP-захват с извлечением I-frames без полного декодирования
    + Motion Detection + Кольцевой буфер
    """
    
    def __init__(
        self,
        rtsp_url: str,
        resolution: Tuple[int, int] = (640, 360),
        fps: int = 25,
        motion_threshold: float = 0.05,
        motion_interval: float = 1.5,
        buffer_seconds: int = 5,
        reconnect_delay: int = 5,
        on_keyframe: Optional[Callable] = None,
        on_motion: Optional[Callable] = None
    ):
        self.rtsp_url = rtsp_url
        self.width, self.height = resolution
        self.fps = fps
        self.reconnect_delay = reconnect_delay
        
        self.motion_detector = MotionDetector(
            threshold=motion_threshold,
            min_interval=motion_interval
        )
        self.ring_buffer = RingBuffer(max_seconds=buffer_seconds, fps=fps)
        
        self.on_keyframe = on_keyframe
        self.on_motion = on_motion
        
        self.ffmpeg_process: Optional[subprocess.Popen] = None
        self.is_running = False
        self.capture_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.frame_size = self.width * self.height * 3
        
        # Последний кадр для MJPEG-стриминга
        self.latest_frame: Optional[bytes] = None
        self.latest_frame_lock = threading.Lock()
        
    def _build_ffmpeg_cmd(self, extract_keyframes: bool = False) -> list:
        """Построение команды FFmpeg"""
        cmd = [
            'ffmpeg',
            '-rtsp_transport', 'tcp',
            '-fflags', 'nobuffer',
            '-flags', 'low_delay',
            '-probesize', '32',
            '-analyzeduration', '0',
            '-max_delay', '500000',
            '-i', self.rtsp_url,
        ]
        
        if extract_keyframes:
            # Извлекаем только I-frames (keyframes)
            cmd.extend(['-skip_frame', 'nokey'])
        
        cmd.extend([
            '-vf', f'yadif=0:-1:0,scale={self.width}:{self.height}:flags=bilinear',
            '-pix_fmt', 'bgr24',
            '-vcodec', 'rawvideo',
            '-threads', '1',
            '-an', '-sn',
            '-f', 'rawvideo',
            'pipe:1'
        ])
        
        return cmd
    
    def _read_frame(self) -> Optional[np.ndarray]:
        """Чтение одного кадра из FFmpeg stdout"""
        buffer = bytearray()
        
        while len(buffer) < self.frame_size and not self._stop_event.is_set():
            to_read = self.frame_size - len(buffer)
            chunk = self.ffmpeg_process.stdout.read(min(to_read, 65536))
            if not chunk:
                if len(buffer) == 0:
                    return None
                # Неполный кадр - ждем еще
                time.sleep(0.001)
                continue
            buffer.extend(chunk)
        
        if len(buffer) == self.frame_size:
            frame = np.frombuffer(bytes(buffer), dtype=np.uint8)
            return frame.reshape((self.height, self.width, 3))
        
        return None
    
    def _start_ffmpeg(self):
        """Запуск FFmpeg процесса"""
        # Маскируем пароль для вывода в лог
        display_url = self.rtsp_url
        if '@' in display_url:
            # Показываем URL без пароля
            parts = display_url.split('@')
            auth_part = parts[0].split('://')[-1]
            if ':' in auth_part:
                display_url = display_url.replace(auth_part.split(':')[1], '***')
        
        print(f"[RTSP] Подключение к {display_url} ({self.width}x{self.height})")
        cmd = self._build_ffmpeg_cmd(extract_keyframes=False)
        
        # Показываем команду без полного URL
        cmd_display = []
        skip_next = False
        for i, arg in enumerate(cmd):
            if skip_next:
                skip_next = False
                continue
            if arg == '-i':
                cmd_display.append('-i')
                cmd_display.append(display_url)
                skip_next = True
            else:
                cmd_display.append(arg)
        print(f"[RTSP] FFmpeg cmd: {' '.join(cmd_display)}")
        
        try:
            # Открываем лог файл для stderr
            self._stderr_file = open('/tmp/ffmpeg_stderr.log', 'w')
            
            self.ffmpeg_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=self._stderr_file,  # Перенаправляем stderr в файл
                bufsize=0,  # Небуферизованный вывод
                shell=False
            )
            
            print("[RTSP] FFmpeg процесс запущен, PID:", self.ffmpeg_process.pid)
            
        except FileNotFoundError:
            print("[ERROR] FFmpeg не найден! Установите: sudo apt install ffmpeg")
            raise
    
    def _read_frames(self):
        """Основной цикл чтения кадров"""
        frame_counter = 0
        reconnect_count = 0
        first_frame_received = False
        
        while not self._stop_event.is_set():
            try:
                # Проверяем FFmpeg
                if self.ffmpeg_process is None or self.ffmpeg_process.poll() is not None:
                    reconnect_count += 1
                    if reconnect_count <= 3 or reconnect_count % 10 == 0:
                        print(f"[RTSP] Переподключение #{reconnect_count}...")
                    self._start_ffmpeg()
                    first_frame_received = False
                    time.sleep(2)  # Ждем инициализации FFmpeg
                    continue
                
                # Читаем кадр
                frame = self._read_frame()
                if frame is None:
                    if not first_frame_received:
                        # Просто ждем, не выбрасываем ошибку
                        time.sleep(0.01)
                        continue
                
                if not first_frame_received:
                    h, w = frame.shape[:2]
                    print(f"[RTSP] ✅ Первый кадр получен! Размер: {w}x{h}, Ожидалось: {self.width}x{self.height}")
                    if h != self.height or w != self.width:
                        print(f"[RTSP] ⚠️ ВНИМАНИЕ: Размер кадра ({w}x{h}) не совпадает с ожидаемым ({self.width}x{self.height})!")
                    first_frame_received = True
                    reconnect_count = 0  # Сброс счетчика при успехе
                
                timestamp = datetime.utcnow().isoformat()
                frame_counter += 1
                
                # Добавляем в кольцевой буфер
                self.ring_buffer.add(frame, timestamp)
                
                # Motion Detection
                motion_triggered, motion_score = self.motion_detector.process(frame)
                
                if motion_triggered:
                    event = MotionEvent(
                        timestamp=timestamp,
                        frame=frame.copy(),
                        motion_score=motion_score,
                        is_keyframe=True
                    )
                    
                    if self.on_motion:
                        self.on_motion(event)
                    
                    # Отправляем ключевой кадр
                    if self.on_keyframe:
                        context = self.ring_buffer.get_context(count=2)
                        self.on_keyframe(event, context)
                
                # Кодируем для MJPEG-стриминга
                ret, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if ret:
                    with self.latest_frame_lock:
                        self.latest_frame = jpeg.tobytes()
                
                # Логирование каждую секунду (~25 кадров)
                if frame_counter % 25 == 0:
                    status = "🟢 MOTION" if motion_triggered else "⚪"
                    print(f"[RTSP] Frame {frame_counter}: motion={motion_score:.4f} {status}")
                
                # Детальное логирование каждые 100 кадров (4 секунды)
                if frame_counter % 100 == 0:
                    h, w = frame.shape[:2]
                    jpeg_size = len(self.latest_frame) if self.latest_frame else 0
                    print(f"[RTSP] 📊 Статистика: кадр #{frame_counter}, размер {w}x{h}, JPEG {jpeg_size//1024}KB")
                    
            except Exception as e:
                print(f"[RTSP] Ошибка: {e}")
                # Выводим последние строки лога FFmpeg
                try:
                    with open('/tmp/ffmpeg_stderr.log', 'r') as f:
                        lines = f.readlines()
                        if lines:
                            print("[RTSP] FFmpeg log (последние 5 строк):")
                            for line in lines[-5:]:
                                print(f"  > {line.strip()}")
                except:
                    pass
                self._kill_ffmpeg()
                time.sleep(self.reconnect_delay)
    
    def _kill_ffmpeg(self):
        """Убийство FFmpeg процесса"""
        if self.ffmpeg_process:
            try:
                self.ffmpeg_process.kill()
                self.ffmpeg_process.wait(timeout=1)
            except:
                pass
            self.ffmpeg_process = None
        
        # Закрываем лог файл
        if hasattr(self, '_stderr_file') and self._stderr_file:
            try:
                self._stderr_file.close()
            except:
                pass
    
    def get_latest_frame(self) -> Optional[bytes]:
        """Получение последнего кадра"""
        with self.latest_frame_lock:
            return self.latest_frame
    
    def start(self):
        """Запуск захвата"""
        print("[RTSP] Запуск захвата...")
        self.is_running = True
        self._stop_event.clear()
        self.capture_thread = threading.Thread(target=self._read_frames, daemon=True)
        self.capture_thread.start()
    
    def stop(self):
        """Остановка захвата"""
        print("[RTSP] Остановка...")
        self._stop_event.set()
        self._kill_ffmpeg()
        if self.capture_thread:
            self.capture_thread.join(timeout=2)
        self.is_running = False
