# 🤖 Telegram Bot - Log Analyzer

Telegram бот для взаимодействия с Log Analyzer API. Позволяет пользователям отправлять лог-файлы на анализ и получать результаты в формате XLSX.

## ✨ Возможности

### 📩 Отправка лог-файлов

Пользователи могут отправлять:
- **Один файл** (.txt, .log, .zip)
- **Несколько файлов** (альбом) - автоматически упаковываются в ZIP
- **ZIP архив** с несколькими логами и CSV правилами

### 📊 Получение результатов

- **XLSX отчет** с обнаруженными аномалиями и проблемами
- Формат отчета совместим с predict.py
- Автоматическая отправка файла в чат

### 🤖 Подключение к потоку аномалий

- **Real-time уведомления** об аномалиях через WebSocket
- Поддержка множественных пользователей
- Автоматическое восстановление подключений после рестарта бота

## 🚀 Установка

### Предварительные требования

- Python 3.11+
- Telegram Bot Token (получить у [@BotFather](https://t.me/botfather))
- Работающий Log Analyzer API


## ⚙️ Конфигурация

### 1. Создайте `config/config.ini`

```ini
[bot]
token = YOUR_BOT_TOKEN_FROM_BOTFATHER
secret_key = your-super-secret-key-for-hmac-signature

[api]
base_url = http://localhost:8000
timeout = 300

[websocket]
url = ws://localhost:8765
```

### 2. Убедитесь, что API настроен

В корневом `.env` должен быть тот же `BOT_SECRET_KEY`:

```env
BOT_SECRET_KEY=your-super-secret-key-for-hmac-signature
```

**ВАЖНО**: `secret_key` в `config.ini` должен совпадать с `BOT_SECRET_KEY` в `.env`!


## 📖 Использование

### Запуск бота

```bash
cd bot
python bot.py
```

### Команды

- `/start` - Начало работы с ботом
- `/help` - Помощь
- `/connect_logs` - Подключение к потоку аномалий

### Workflow: Отправка одного файла

```
1. Пользователь: нажимает "📩 Отправить лог-файлы"
2. Бот: "📤 Шаг 1/2: Отправь мне лог-файлы..."
3. Пользователь: отправляет app.log
4. Бот: "✅ Лог-файл app.log получен! Шаг 2/2: Теперь отправь CSV..."
5. Пользователь: отправляет rules.csv
6. Бот: "⏳ Анализирую файлы..."
7. Бот: отправляет XLSX файл с результатами
8. Бот: "✅ Анализ завершен!"
```

### Workflow: Отправка нескольких файлов (альбом)

```
1. Пользователь: нажимает "📩 Отправить лог-файлы"
2. Бот: "📤 Шаг 1/2: Отправь мне лог-файлы..."
3. Пользователь: выбирает app.log, server.log, db.log и отправляет как альбом
4. Бот: "✅ Получено 3 лог-файл(ов)! Шаг 2/2: Теперь отправь CSV..."
5. Пользователь: отправляет rules.csv
6. Бот: "⏳ Анализирую файлы..."
7. Бот: отправляет XLSX файл с результатами
8. Бот: "✅ Анализ завершен!"
```

**Примечание**: Несколько файлов автоматически упаковываются в ZIP архив перед отправкой на API.

### Workflow: Отправка ZIP архива

```
1. Пользователь: нажимает "📩 Отправить лог-файлы"
2. Бот: "📤 Шаг 1/2: Отправь мне лог-файлы..."
3. Пользователь: отправляет logs.zip (содержит логи + rules.csv)
4. Бот: "✅ Лог-файл logs.zip получен! Шаг 2/2: Теперь отправь CSV..."
5. Пользователь: отправляет rules.csv (или пропускает, если CSV в архиве)
6. Бот: "⏳ Анализирую файлы..."
7. Бот: отправляет XLSX файл с результатами
8. Бот: "✅ Анализ завершен!"
```

### Результаты анализа (XLSX формат)

Бот отправляет файл `detected_anomalies.xlsx` с колонками:

| Case_ID | Anomaly_ID | Problem_ID | Log_File | Line_Num | Log_Text |
|---------|------------|------------|----------|----------|----------|
| 1 | A001 | P001 | app.log | 125 | 2024-01-10T12:30:00 ERROR... |

### Подключение к потоку аномалий

```
1. Пользователь: нажимает "🤖 Подключиться к потоку аномалий"
2. Бот: "🔗 Ты подключен к потоку аномалий логов с сервера"
3. Бот: начинает отправлять real-time уведомления
4. Пользователь: нажимает "❌ Отключиться"
5. Бот: "❌ Вы отключены от потока логов"
```

## 🏗️ Архитектура

### Структура проекта

```
bot/
├── config/
│   ├── config.ini          # Конфигурация бота (INI формат)
│   └── config.py           # Функции чтения конфига
├── handlers/
│   ├── command_handlers.py # Обработчики команд (/start, /help)
│   └── message_handlers.py # Обработчики сообщений и файлов
├── keyboards/
│   └── main_keyboard.py    # Клавиатуры (ReplyKeyboardMarkup)
├── states/
│   └── main_state.py       # FSM состояния (aiogram States)
├── storage/
│   └── storage.py          # SQLite storage для FSM
├── utils/
│   ├── api_signature.py    # HMAC подпись для API
│   └── api_client.py       # HTTP клиент для API
├── logs/                   # Временные файлы (auto-cleanup)
├── database.db             # SQLite БД для FSM состояний
└── bot.py                  # Точка входа
```

### Компоненты

#### 1. FSM (Finite State Machine)

См. `bot/states/main_state.py`:

```python
from aiogram.fsm.state import State, StatesGroup

class ClientState(StatesGroup):
    sending_log_file = State()          # Ожидание лог-файлов
    sending_csv_file = State()          # Ожидание CSV файла
    connecting_to_log_stream = State()  # Подключен к WebSocket
```

**Логика переходов:**
```
[Initial]
    → sending_log_file (пользователь нажал "📩 Отправить лог-файлы")
    → sending_csv_file (получен лог-файл)
    → [Clear] (получен CSV, анализ завершен)

[Initial]
    → connecting_to_log_stream (пользователь нажал "🤖 Подключиться")
    → [Clear] (пользователь нажал "❌ Отключиться")
```

#### 2. API Client

См. `bot/utils/api_client.py:10`:

```python
class APIClient:
    """Клиент для работы с Log Analyzer API"""

    def __init__(self):
        self.base_url = get_api_base_url()
        self.secret_key = get_secret_key()
        self.timeout = get_api_timeout()

    async def analyze_logs(
        self,
        user_id: int,
        log_file_path: str,
        csv_file_path: Optional[str] = None,
        output_format: str = "json"
    ) -> Dict[str, Any]:
        """Отправляет лог-файл на анализ"""
        headers = self._create_headers(user_id)

        async with httpx.AsyncClient(timeout=float(self.timeout)) as client:
            files = {
                "log_files": (filename, file_content, "application/octet-stream")
            }
            if csv_file_path:
                files["csv_file"] = (csv_filename, csv_content, "text/csv")

            response = await client.post(
                f"{self.base_url}/api/v1/analyze",
                headers=headers,
                files=files,
                params={"output_format": output_format}
            )

            response.raise_for_status()
            return response.json() if output_format == "json" else {"xlsx_content": response.content}
```

**Особенности:**
- Автоматическое создание HMAC подписи
- Поддержка таймаута (300 секунд по умолчанию)
- Обработка разных форматов ответа (JSON, XLSX, CSV)

#### 3. HMAC Signature

См. `bot/utils/api_signature.py`:

```python
def create_api_signature(user_id: int, secret_key: str) -> Dict[str, str]:
    """
    Создает заголовки с HMAC-SHA256 подписью

    Returns:
        {
            "X-Telegram-User-Id": "123456789",
            "X-Timestamp": "1704902400",
            "X-Signature": "abc123..."
        }
    """
    timestamp = str(int(time.time()))
    message = f"{user_id}:{timestamp}"
    signature = hmac.new(
        secret_key.encode(),
        message.encode(),
        hashlib.sha256
    ).hexdigest()

    return {
        "X-Telegram-User-Id": str(user_id),
        "X-Timestamp": timestamp,
        "X-Signature": signature
    }
```

#### 4. Message Handlers

См. `bot/handlers/message_handlers.py:139`:

**Обработка одного файла:**
```python
@dp.message(ClientState.sending_log_file, F.document, ~F.media_group_id)
async def handle_single_log_file(message: Message, bot: Bot, state: FSMContext):
    doc: Document = message.document

    # Валидация расширения
    if not doc.file_name.endswith(('.txt', '.log', '.zip')):
        await message.answer("⚠️ Файл не поддерживается...")
        return

    # Скачивание файла
    file_path = f"logs/{doc.file_name}"
    file = await bot.get_file(doc.file_id)
    await bot.download_file(file.file_path, file_path)

    # Сохранение в state
    await state.update_data(log_file_path=file_path)
    await state.set_state(ClientState.sending_csv_file)
```

**Обработка альбома (несколько файлов):**
```python
@dp.message(ClientState.sending_log_file, F.document, F.media_group_id)
async def handle_media_group_logs(message: Message, album: List[Message], bot: Bot, state: FSMContext):
    files_list = []

    # Скачиваем все файлы
    for msg in album:
        doc: Document = msg.document
        file_path = f"logs/{doc.file_name}"
        file = await bot.get_file(doc.file_id)
        await bot.download_file(file.file_path, file_path)
        files_list.append((file_path, doc.file_name))

    # Создаем ZIP
    zip_path = f"logs/{album[0].media_group_id}.zip"
    with zipfile.ZipFile(zip_path, "w") as zipf:
        for path, name in files_list:
            zipf.write(path, arcname=name)

    # Удаляем отдельные файлы
    for path, _ in files_list:
        os.remove(path)

    # Сохраняем ZIP в state
    await state.update_data(log_file_path=zip_path)
    await state.set_state(ClientState.sending_csv_file)
```

**Обработка CSV и отправка на анализ:**
```python
@dp.message(ClientState.sending_csv_file, F.document)
async def handle_csv_file(message: Message, bot: Bot, state: FSMContext):
    # Скачиваем CSV
    csv_path = f"logs/{doc.file_name}"

    # Получаем путь к лог-файлу из state
    data = await state.get_data()
    log_file_path = data.get('log_file_path')

    # Отправляем на анализ
    result = await api_client.analyze_logs(
        user_id=message.from_user.id,
        log_file_path=log_file_path,
        csv_file_path=csv_path,
        output_format="xlsx"
    )

    # Отправляем XLSX пользователю
    xlsx_content = result.get("xlsx_content")
    with open("logs/detected_anomalies.xlsx", "wb") as f:
        f.write(xlsx_content)

    await message.answer_document(
        FSInputFile("logs/detected_anomalies.xlsx"),
        caption="📊 Результаты анализа логов в формате XLSX"
    )

    # Cleanup
    os.remove(log_file_path)
    os.remove(csv_path)
    await state.clear()
```

#### 5. WebSocket Stream

См. `bot/handlers/message_handlers.py:82`:

```python
active_users: set[int] = set()

async def broadcast_log_stream(bot: Bot):
    """Подключение к WebSocket и broadcast пользователям"""
    server_url = get_server_url()  # ws://localhost:8765

    async with websockets.connect(server_url) as websocket:
        print("🔌 Подключено к серверу логов")
        while True:
            message_data = await websocket.recv()

            # Отправляем всем подключенным пользователям
            for user_id in list(active_users):
                try:
                    await bot.send_message(user_id, f"📜 {message_data}")
                except Exception:
                    active_users.discard(user_id)
```

**Lifecycle:**
- Стартует при запуске бота, если есть активные пользователи
- Останавливается, когда последний пользователь отключается
- Автоматически восстанавливает активных пользователей после рестарта

#### 6. Storage (FSM Persistence)

См. `bot/storage/storage.py`:

```python
from aiogram.fsm.storage.base import BaseStorage
import sqlite3

class SQLiteStorage(BaseStorage):
    """SQLite хранилище для FSM состояний"""

    def __init__(self, db_path: str = "database.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fsm_data (
                key TEXT PRIMARY KEY,
                state TEXT,
                data TEXT
            )
        """)
        conn.commit()
        conn.close()
```

**Преимущества:**
- Состояния сохраняются между рестартами
- Автоматическое восстановление подключений к WebSocket

## 🔒 Безопасность

### 1. HMAC-SHA256 Аутентификация

Каждый запрос к API подписывается:

```python
# Создание подписи
user_id = 123456789
timestamp = int(time.time())
message = f"{user_id}:{timestamp}"
signature = hmac.new(secret_key.encode(), message.encode(), hashlib.sha256).hexdigest()

# Заголовки
headers = {
    "X-Telegram-User-Id": str(user_id),
    "X-Timestamp": str(timestamp),
    "X-Signature": signature
}
```

### 2. Защита от Replay атак

- **Timestamp window**: API отклоняет запросы старше 60 секунд
- **Nonce tracking**: API проверяет, что `user_id:timestamp` используется только один раз

### 3. Валидация файлов

```python
# Разрешенные расширения
allowed_extensions = ('.txt', '.log', '.zip', '.csv')

if not filename.endswith(allowed_extensions):
    await message.answer("⚠️ Файл не поддерживается")
    return
```

### 4. Автоматическая очистка

```python
finally:
    # Удаляем все временные файлы
    if os.path.exists(log_file_path):
        os.remove(log_file_path)
    if os.path.exists(csv_path):
        os.remove(csv_path)
    await state.clear()
```


## 📝 Примечания

- **Временные файлы** сохраняются в `logs/` и автоматически удаляются
- **ZIP архивы** создаются для альбомов автоматически
- **FSM состояния** сохраняются в `database.db`
- **Таймаут API** по умолчанию 300 секунд (5 минут)
- **WebSocket** подключение восстанавливается автоматически после рестарта

## 🔗 Связанные документы

- [Общая документация проекта](../README.md)
- [API документация](../app/README.md)

## 🐛 Troubleshooting

### Проблема: "Невалидная подпись запроса"

**Решение:**
- Проверьте, что `secret_key` в `config.ini` совпадает с `BOT_SECRET_KEY` в `.env`
- Убедитесь, что время на сервере синхронизировано


### Проблема: "Запрос устарел"

**Решение:**
- Проверьте системное время
- Убедитесь, что разница времени между клиентом и сервером < 60 секунд

### Проблема: Бот не отвечает

**Решение:**
- Проверьте, что API запущено (`http://localhost:8000/api/v1/health`)
- Проверьте токен бота в `config.ini`
- Проверьте логи бота в консоли
