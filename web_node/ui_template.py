"""
HTML шаблон для веб-интерфейса
"""

HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Cognitive Sentry - AI Video Analytics</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            background: #0a0a0a;
            color: #fff;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            overflow: hidden;
        }
        .container {
            display: flex;
            height: 100vh;
        }
        .video-section {
            flex: 1;
            display: flex;
            flex-direction: column;
            position: relative;
        }
        .video-container {
            flex: 1;
            position: relative;
            background: #000;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        #videoStream, #overlayCanvas {
            position: absolute;
            max-width: 100%;
            max-height: 100%;
        }
        #overlayCanvas {
            pointer-events: none;
            z-index: 10;
        }
        .status-bar {
            position: absolute;
            top: 10px;
            left: 10px;
            display: flex;
            gap: 15px;
            background: rgba(0,0,0,0.8);
            padding: 10px 15px;
            border-radius: 8px;
            font-size: 12px;
            z-index: 20;
        }
        .status-indicator {
            display: flex;
            align-items: center;
            gap: 5px;
        }
        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #333;
        }
        .status-dot.online { background: #00ff00; box-shadow: 0 0 5px #00ff00; }
        .status-dot.offline { background: #ff0000; }
        .status-dot.processing { 
            background: #ffaa00; 
            animation: pulse 1s infinite;
        }
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }
        
        .sidebar {
            width: 400px;
            background: #1a1a1a;
            border-left: 1px solid #333;
            display: flex;
            flex-direction: column;
            overflow-y: auto;
        }
        .panel {
            padding: 15px;
            border-bottom: 1px solid #333;
        }
        .panel h3 {
            font-size: 13px;
            margin-bottom: 12px;
            color: #888;
            text-transform: uppercase;
            letter-spacing: 1px;
        }
        
        /* Настройки детекции */
        .prompt-input {
            width: 100%;
            min-height: 80px;
            padding: 10px;
            background: #252525;
            border: 1px solid #444;
            border-radius: 6px;
            color: #fff;
            font-size: 13px;
            resize: vertical;
            font-family: inherit;
        }
        .prompt-input:focus {
            outline: none;
            border-color: #0066cc;
        }
        .settings-row {
            display: flex;
            gap: 10px;
            margin-top: 10px;
        }
        .settings-row label {
            font-size: 12px;
            color: #888;
        }
        .settings-row input {
            background: #252525;
            border: 1px solid #444;
            color: #fff;
            padding: 5px 10px;
            border-radius: 4px;
            width: 80px;
        }
        .btn-primary {
            background: #0066cc;
            color: #fff;
            border: none;
            padding: 10px 20px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 13px;
            margin-top: 10px;
            width: 100%;
        }
        .btn-primary:hover { background: #0088ff; }
        
        /* BBox на canvas */
        .bbox {
            position: absolute;
            border: 3px solid;
            pointer-events: none;
        }
        .bbox-label {
            position: absolute;
            top: -25px;
            left: 0;
            background: inherit;
            color: #000;
            padding: 2px 8px;
            font-size: 12px;
            font-weight: bold;
            border-radius: 3px;
        }
        
        /* Детекции */
        .detection-list {
            max-height: 200px;
            overflow-y: auto;
        }
        .detection-item {
            background: #252525;
            padding: 10px;
            margin-bottom: 8px;
            border-radius: 6px;
            border-left: 3px solid;
        }
        .detection-item.critical { border-left-color: #ff0000; }
        .detection-item.high { border-left-color: #ff8800; }
        .detection-item.low { border-left-color: #ffcc00; }
        .detection-item.none { border-left-color: #00ff00; }
        .detection-item .label {
            font-size: 11px;
            color: #888;
        }
        .detection-item .value {
            font-size: 13px;
            color: #fff;
        }
        
        /* Лог анализа */
        .analysis-log {
            max-height: 150px;
            overflow-y: auto;
            font-size: 11px;
            font-family: monospace;
            background: #0d0d0d;
            padding: 10px;
            border-radius: 4px;
        }
        .log-entry {
            margin-bottom: 5px;
            padding: 3px 0;
            border-bottom: 1px solid #222;
        }
        .log-time { color: #666; }
        .log-info { color: #4a9eff; }
        .log-success { color: #4aff4a; }
        .log-error { color: #ff4a4a; }
    </style>
</head>
<body>
    <div class="container">
        <div class="video-section">
            <div class="video-container" id="videoContainer">
                <img id="videoStream" src="/stream.mjpg" alt="Video Stream">
                <canvas id="overlayCanvas"></canvas>
                
                <div class="status-bar">
                    <div class="status-indicator">
                        <div class="status-dot" id="aiStatus"></div>
                        <span id="aiStatusText">AI</span>
                    </div>
                    <div class="status-indicator">
                        <div class="status-dot" id="streamStatus"></div>
                        <span>Stream</span>
                    </div>
                    <div class="status-indicator">
                        <span id="detectionCount">0 объектов</span>
                    </div>
                    <div class="status-indicator">
                        <span id="lastAnalysis">--</span>
                    </div>
                </div>
            </div>
        </div>
        
        <div class="sidebar">
            <!-- Настройки детекции -->
            <div class="panel">
                <h3>🔍 Что детектить</h3>
                <textarea id="detectionPrompt" class="prompt-input" placeholder="Опишите что искать...
Например:
- человек с поднятыми руками
- человек лежит на полу
- человек бежит">{default_prompt}</textarea>
                <div class="settings-row">
                    <label>Интервал (сек):</label>
                    <input type="number" id="intervalInput" value="3" min="1" max="30" step="0.5">
                </div>
                <button class="btn-primary" onclick="updateSettings()">💾 Применить настройки</button>
                <button class="btn-primary" onclick="testAPI()" style="background: #444; margin-top: 5px;">🧪 Проверить API</button>
                <div id="currentPromptDisplay" style="margin-top: 10px; padding: 8px; background: #252525; border-radius: 4px; font-size: 11px; color: #888;">
                    Текущий промпт: <span id="currentPromptText" style="color: #4a9eff;">-</span>
                </div>
            </div>
            
            <!-- Текущие детекции -->
            <div class="panel">
                <h3>📊 Обнаруженные объекты</h3>
                <div id="detectionList" class="detection-list">
                    <p style="color: #666; font-size: 12px;">Ожидание анализа...</p>
                </div>
            </div>
            
            <!-- Лог анализа -->
            <div class="panel">
                <h3>📝 Лог анализа</h3>
                <div id="analysisLog" class="analysis-log">
                    <div class="log-entry">
                        <span class="log-time">--:--:--</span>
                        <span class="log-info">Система запущена</span>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        // БАЗОВАЯ ПРОВЕРКА
        console.log('JavaScript запущен!');
        
        const ws = new WebSocket('ws://' + window.location.host + '/ws');
        const canvas = document.getElementById('overlayCanvas');
        const ctx = canvas.getContext('2d');
        const video = document.getElementById('videoStream');
        const videoContainer = document.getElementById('videoContainer');
        
        let currentDetections = [];
        let isProcessing = false;
        
        // Проверка элементов
        console.log('Canvas:', canvas);
        console.log('Video:', video);
        console.log('Prompt input:', document.getElementById('detectionPrompt'));
        
        // WebSocket
        ws.onopen = () => {{
            console.log('WebSocket подключен');
            log('WebSocket подключен', 'info');
            // Загружаем настройки сразу
            loadSettings();
        };
        
        ws.onerror = (error) => {{
            console.error('WebSocket ошибка:', error);
            log('WebSocket ошибка', 'error');
        };
        
        ws.onmessage = (event) => {{
            const msg = JSON.parse(event.data);
            handleMessage(msg);
        };
        
        ws.onclose = () => log('WebSocket отключен', 'error');
        
        function handleMessage(msg) {{
            switch(msg.type) {{
                case 'status':
                    updateStatus(msg.payload);
                    break;
                case 'analysis_result':
                    handleAnalysisResult(msg.payload);
                    break;
                case 'motion_detected':
                    log(`Motion detected: ${msg.payload.score.toFixed(4)}`, 'info');
                    break;
            }
        }
        
        function handleAnalysisResult(payload) {{
            isProcessing = false;
            updateAIStatus('online');
            
            const detections = payload.detections || [];
            currentDetections = detections;
            
            // ОТЛАДКА
            console.log('Received analysis_result:', payload);
            console.log('Detections:', detections);
            
            // Обновляем счетчик
            document.getElementById('detectionCount').textContent = 
                `${detections.length} объектов`;
            
            // Обновляем время последнего анализа
            const now = new Date().toLocaleTimeString();
            document.getElementById('lastAnalysis').textContent = now;
            
            // Лог
            if (detections.length > 0) {{
                log(`Найдено ${detections.length} объектов`, 'success');
                // Показываем первый bbox для отладки
                if (detections[0].object_bbox) {{
                    log(`BBox[0]: [${detections[0].object_bbox.join(', ')}]`, 'info');
                }
            } else {{
                log('Объекты не найдены', 'info');
            }
            
            // Обновляем список
            updateDetectionList(detections);
            
            // Рисуем bbox
            drawDetections();
        }
        
        function updateDetectionList(detections) {{
            const list = document.getElementById('detectionList');
            if (detections.length === 0) {{
                list.innerHTML = '<p style="color: #666; font-size: 12px;">Объекты не обнаружены</p>';
                return;
            }
            
            list.innerHTML = detections.map((d, i) => `
                <div class="detection-item ${d.threat_level}">
                    <div class="label">Объект ${i+1}</div>
                    <div class="value">${d.reasoning || 'Неизвестно'}</div>
                    <div class="label">Уверенность: ${(d.confidence * 100).toFixed(1)}%</div>
                </div>
            `).join('');
        }
        
        function drawDetections() {{
            canvas.width = video.clientWidth;
            canvas.height = video.clientHeight;
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            
            // ОТЛАДКА
            if (currentDetections.length > 0) {{
                console.log('Drawing detections:', currentDetections.length, 
                    'Canvas:', canvas.width, 'x', canvas.height,
                    'Video:', video.clientWidth, 'x', video.clientHeight);
            }
            
            const colors = {{
                critical: '#ff0000',
                high: '#ff8800',
                low: '#ffcc00',
                none: '#00ff00'
            };
            
            currentDetections.forEach((det, i) => {{
                const [x1, y1, x2, y2] = det.object_bbox;
                const w = video.clientWidth;
                const h = video.clientHeight;
                
                // Проверяем диапазон координат (0-1 или пиксели)
                const isNormalized = x2 <= 1.0 && y2 <= 1.0;
                
                // Конвертируем в пиксели
                const px1 = isNormalized ? x1 * w : x1;
                const py1 = isNormalized ? y1 * h : y1;
                const px2 = isNormalized ? x2 * w : x2;
                const py2 = isNormalized ? y2 * h : y2;
                
                // ОТЛАДКА
                console.log(`BBox ${i}: [${x1.toFixed(2)}, ${y1.toFixed(2)}, ${x2.toFixed(2)}, ${y2.toFixed(2)}] ` +
                    `-> pixels: [${px1.toFixed(0)}, ${py1.toFixed(0)}, ${px2.toFixed(0)}, ${py2.toFixed(0)}] ` +
                    `(isNormalized: ${isNormalized})`);
                
                const color = colors[det.threat_level] || '#00ff00';
                
                // Рисуем bbox
                ctx.strokeStyle = color;
                ctx.lineWidth = 3;
                ctx.strokeRect(px1, py1, px2 - px1, py2 - py1);
                
                // Рисуем подпись
                ctx.fillStyle = color;
                ctx.fillRect(px1, py1 - 25, 120, 25);
                ctx.fillStyle = '#000';
                ctx.font = 'bold 12px sans-serif';
                ctx.fillText(`${i+1}: ${(det.confidence * 100).toFixed(0)}%`, px1 + 5, py1 - 8);
            });
        }
        
        function updateStatus(payload) {{
            if (payload.processing) {{
                isProcessing = true;
                updateAIStatus('processing');
            }
        }
        
        function updateAIStatus(status) {{
            const dot = document.getElementById('aiStatus');
            const text = document.getElementById('aiStatusText');
            
            dot.className = 'status-dot ' + status;
            
            if (status === 'processing') {{
                text.textContent = 'Анализ...';
            } else if (status === 'online') {{
                text.textContent = 'AI';
            } else {{
                text.textContent = 'AI Offline';
            }
        }
        
        function log(message, type = 'info') {{
            const logEl = document.getElementById('analysisLog');
            const time = new Date().toLocaleTimeString();
            const entry = document.createElement('div');
            entry.className = 'log-entry';
            entry.innerHTML = `
                <span class="log-time">${time}</span>
                <span class="log-${type}">${message}</span>
            `;
            logEl.insertBefore(entry, logEl.firstChild);
            
            // Ограничиваем количество записей
            while (logEl.children.length > 20) {{
                logEl.removeChild(logEl.lastChild);
            }
        }
        
        async function updateSettings() {{
            const prompt = document.getElementById('detectionPrompt').value;
            const interval = parseFloat(document.getElementById('intervalInput').value);
            
            console.log('Saving settings:', {{ prompt: prompt.substring(0, 50) + '...', interval });
            log('Сохранение настроек...', 'info');
            
            try {{
                const response = await fetch('/api/settings', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'},
                    body: JSON.stringify({{
                        detection_prompt: prompt,
                        analysis_interval: interval
                    })
                });
                
                console.log('Response status:', response.status);
                const result = await response.json();
                console.log('Response:', result);
                
                if (response.ok) {{
                    log('Настройки сохранены: ' + result.settings.detection_prompt.substring(0, 30) + '...', 'success');
                    // Обновляем отображение текущего промпта
                    document.getElementById('currentPromptText').textContent = result.settings.detection_prompt;
                } else {{
                    log('Ошибка сохранения: ' + (result.error || 'unknown'), 'error');
                }
            } catch (e) {{
                console.error('Error:', e);
                log('Ошибка сети: ' + e.message, 'error');
            }
        }
        
        async function loadSettings() {{
            console.log('loadSettings() вызван');
            try {{
                console.log('Запрашиваем /api/settings...');
                const response = await fetch('/api/settings');
                console.log('Ответ получен:', response.status);
                const settings = await response.json();
                console.log('Настройки:', settings);
                
                document.getElementById('detectionPrompt').value = settings.detection_prompt;
                document.getElementById('intervalInput').value = settings.analysis_interval;
                document.getElementById('currentPromptText').textContent = settings.detection_prompt;
                log('Загружен промпт: ' + settings.detection_prompt.substring(0, 40) + '...', 'success');
            } catch (e) {{
                console.error('Ошибка loadSettings:', e);
                log('Ошибка загрузки: ' + e.message, 'error');
            }
        }
        
        // Тест API
        async function testAPI() {{
            console.log('testAPI() вызван');
            log('Тестирование API...', 'info');
            
            try {{
                // GET test
                const response = await fetch('/api/settings');
                const settings = await response.json();
                log('GET /api/settings: ' + settings.detection_prompt.substring(0, 30), 'success');
                
                // POST test
                const newPrompt = document.getElementById('detectionPrompt').value;
                const postResponse = await fetch('/api/settings', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'},
                    body: JSON.stringify({{
                        detection_prompt: newPrompt,
                        analysis_interval: 3
                    })
                });
                const result = await postResponse.json();
                if (result.status === 'ok') {{
                    log('POST /api/settings: OK - ' + result.settings.detection_prompt.substring(0, 30), 'success');
                    document.getElementById('currentPromptText').textContent = result.settings.detection_prompt;
                } else {{
                    log('POST failed: ' + result.error, 'error');
                }
            } catch (e) {{
                console.error('testAPI error:', e);
                log('API тест failed: ' + e.message, 'error');
            }
        }
        
        // Обновляем canvas при изменении размера видео
        video.onload = drawDetections;
        window.onresize = drawDetections;
        
        // Периодически перерисовываем (для fade-out эффекта)
        setInterval(drawDetections, 100);
    </script>
</body>
</html>'''
