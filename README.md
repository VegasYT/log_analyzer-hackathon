# 🔍 Log Analyzer (В РАМКАХ ХАКАТОНА АТОМИКХАК 3.0)

Система для анализа лог-файлов с использованием машинного обучения для обнаружения проблем и аномалий.

Проект состоит из двух основных компонентов:
- **API** (FastAPI) - сервер для анализа логов
- **Telegram Bot** - интерфейс для пользователей

## 🔗 Важные ссылки

- [Демо Telegram-бота](https://t.me/logzilla_bot)
- [Скринкаст рабочего прототипа](https://disk.yandex.ru/i/SuB4Hf7O-mOpzg)
- [Презентация решения](https://disk.yandex.ru/i/1XjQ6_alZ7LEYg)

## 📁 Структура проекта

```
analyze_log/
├── app/                          # FastAPI приложение
│   ├── api/                     # API endpoints
│   │   ├── routes/
│   │   │   └── analyze.py       # Роуты для анализа логов
│   │   └── dependencies.py      # Зависимости (проверка подписи)
│   ├── core/
│   │   └── config.py            # Конфигурация приложения
│   ├── db/
│   │   ├── database.py          # Настройка БД
│   │   └── models.py            # ORM модели
│   ├── schemas/
│   │   ├── analyze.py           # Pydantic схемы для анализа
│   │   └── user.py              # Pydantic схемы для пользователей
│   ├── services/
│   │   ├── analysis_service.py  # Сервис обработки анализа
│   │   ├── log_analyzer.py      # ML анализ логов (TF-IDF)
│   │   ├── file_handler.py      # Обработка файлов
│   │   └── user_service.py      # Работа с пользователями
│   └── main.py                  # Точка входа FastAPI
│
├── bot/                         # Telegram Bot
│   ├── config/
│   │   ├── config.ini           # Конфигурация бота
│   │   └── config.py            # Функции чтения конфига
│   ├── handlers/
│   │   ├── command_handlers.py  # Обработчики команд
│   │   └── message_handlers.py  # Обработчики сообщений
│   ├── keyboards/
│   │   └── main_keyboard.py     # Клавиатуры бота
│   ├── states/
│   │   └── main_state.py        # FSM состояния
│   ├── storage/
│   │   └── storage.py           # Хранилище FSM
│   ├── utils/
│   │   ├── api_client.py        # Клиент для API
│   │   └── api_signature.py     # HMAC подпись
│   └── bot.py                   # Точка входа бота
│
├── .env.example                 # Пример конфигурации
├── requirements.txt             # Python зависимости
├── SECURITY.md                  # Документация по безопасности
└── REPLAY_PROTECTION.md         # Защита от replay атак
```

## ✨ Возможности

### API
- **Анализ лог-файлов** с использованием ML (TF-IDF, cosine similarity)
- **Поддержка форматов**: .txt, .log, .zip архивы
- **Классификация** проблем и аномалий на основе CSV правил
- **HMAC-SHA256** аутентификация запросов
- **Защита от replay атак** через timestamp + nonce
- **Управление пользователями** через SQLite БД

### Telegram Bot
- **Отправка лог-файлов** (один файл или несколько)
- **Автоматическое создание ZIP** архивов для множественных файлов
- **Подключение к потоку аномалий** через WebSocket
- **Получение результатов** в формате XLSX
- **Автоматическая очистка** временных файлов

## 🚀 Установка

### Предварительные требования
- Python 3.11+
- pip

### Установка зависимостей

```bash
pip install -r requirements.txt
```

## ⚙️ Конфигурация

### 1. API конфигурация

Создайте файл `.env` на основе `.env.example`:

```bash
cp .env.example .env
```

Отредактируйте `.env`:

```env
# Database
DATABASE_URL=sqlite:///./database.db

# API Settings
API_TITLE=Log Analyzer API
API_VERSION=1.0.0
MAX_FILE_SIZE_MB=100
TEMP_DIR=./temp

# Security
SECRET_KEY=your-secret-key-here-change-in-production
BOT_SECRET_KEY=your-super-secret-key-for-hmac-signature-change-in-production
```

### 2. Bot конфигурация

Отредактируйте `bot/config/config.ini`:

```ini
[bot]
token = YOUR_BOT_TOKEN_FROM_BOTFATHER
secret_key = your-super-secret-key-for-hmac-signature-change-in-production

[api]
base_url = http://localhost:8000
timeout = 300

[websocket]
url = ws://localhost:8765
```

**ВАЖНО**: Значение `secret_key` в `config.ini` должно совпадать с `BOT_SECRET_KEY` в `.env`!

### 3. Инициализация базы данных

```bash
# Создание БД автоматически при первом запуске
python app/main.py
# Или через alembic
alembic revision --autogenerate -m "init"
alembic upgrade head
```

## 🏃 Запуск

### Запуск API

```bash
python app/main.py
```

API будет доступно по адресу: `http://localhost:8000`

Документация (Swagger): `http://localhost:8000/docs`

### Запуск Telegram Bot

```bash
cd bot
python bot.py
```

## 📚 API Документация

### Endpoints

#### `POST /api/v1/analyze`

Анализ лог-файлов с использованием правил классификации.

**Параметры:**
- `log_files` (File): Лог-файлы или ZIP архив
- `csv_file` (File, optional): CSV файл с правилами (обязателен для не-ZIP)
- `output_format` (Query): Формат вывода (`json`, `csv`, `xlsx`)

**Заголовки (обязательные):**
- `X-Telegram-User-Id`: Telegram user ID
- `X-Timestamp`: Unix timestamp запроса
- `X-Signature`: HMAC-SHA256 подпись (`user_id:timestamp`)

**Пример запроса (Python):**

```python
import httpx
import hmac
import hashlib
import time

user_id = 123456789
secret_key = "your-secret-key"
timestamp = str(int(time.time()))

# Создаем подпись
message = f"{user_id}:{timestamp}"
signature = hmac.new(
    secret_key.encode(),
    message.encode(),
    hashlib.sha256
).hexdigest()

# Заголовки
headers = {
    "X-Telegram-User-Id": str(user_id),
    "X-Timestamp": timestamp,
    "X-Signature": signature
}

# Отправляем запрос
async with httpx.AsyncClient() as client:
    files = {
        "log_files": ("app.log", open("app.log", "rb")),
        "csv_file": ("rules.csv", open("rules.csv", "rb"))
    }
    response = await client.post(
        "http://localhost:8000/api/v1/analyze",
        headers=headers,
        files=files,
        params={"output_format": "json"}
    )
    print(response.json())
```

**Пример ответа (JSON):**

```json
{
  "results": [
    {
      "file_name": "app.log",
      "total_lines": 1500,
      "problems_found": [
        {
          "problem_id": "P001",
          "line_number": 125,
          "line_content": "2024-01-10T12:30:00 ERROR database: connection timeout",
          "severity": "high"
        }
      ],
      "anomalies_found": [
        {
          "anomaly_id": "A001",
          "line_number": 125,
          "line_content": "2024-01-10T12:30:00 ERROR database: connection timeout"
        }
      ],
      "summary": "Обнаружено 5 проблем и 3 аномалий из 150 предупреждений"
    }
  ],
  "total_files_processed": 1,
  "processing_time_seconds": 2.45
}
```

#### `GET /api/v1/health`

Проверка здоровья API.

**Ответ:**
```json
{
  "status": "ok",
  "message": "Log Analyzer API работает"
}
```

## 🔒 Безопасность

Система использует многоуровневую защиту:

### 1. HMAC-SHA256 Аутентификация
- Каждый запрос подписывается секретным ключом
- Подпись вычисляется как `HMAC-SHA256(user_id:timestamp, secret_key)`

### 2. Защита от Replay атак
- **Timestamp проверка**: запросы старше 60 секунд отклоняются
- **Nonce проверка**: каждый `user_id:timestamp` может быть использован только один раз
- **In-memory cache**: хранит использованные nonce с автоматической очисткой

### 3. Проверка пользователей
- Только зарегистрированные в БД пользователи могут использовать API

### 4. Валидация файлов
- Ограничение размера файлов (по умолчанию 100MB)
- Проверка расширений файлов
- Автоматическая очистка временных файлов


## 🧪 Как работает анализ

### Алгоритм анализа (TF-IDF + Cosine Similarity)

1. **Подготовка данных**:
   - Загрузка правил классификации из CSV
   - Создание TF-IDF векторизаторов для аномалий и проблем

2. **Парсинг логов**:
   - Извлечение timestamp, level, component, message
   - Фильтрация ERROR и WARNING строк

3. **Классификация** (для каждого WARNING):

   **Приоритет 1: Прямое совпадение**
   - Проверка подстрок: `anomaly_text in warning_message`

   **Приоритет 2: TF-IDF по аномалиям**
   - Если нет прямого совпадения
   - Cosine similarity ≥ 0.25 (ANOM_SIM_THRESH)

   **Приоритет 3: Fallback на проблемы**
   - Если нет кандидатов из аномалий
   - Cosine similarity ≥ 0.12 (TFIDF_PROB_THRESH)

4. **Скоринг кандидатов**:
   ```
   Score = W_WARN_PROB × sim(warn, problem)
         + W_ERR_PROB × sim(error, problem)
         + W_COMP × component_match
         + W_TIME × time_similarity
   ```

   Веса:
   - W_WARN_PROB = 0.45
   - W_ERR_PROB = 0.35
   - W_COMP = 0.10
   - W_TIME = 0.10

5. **Выбор лучшего кандидата** с максимальным score

### Формат CSV правил

```csv
id_аномалии,Аномалия,id_проблемы,Проблемы
A001,connection timeout,P001,database connection failure
A002,memory overflow,P002,memory leak detected
```

## 📝 Логирование

- API логи: автоматически через uvicorn
- Bot логи: выводятся в консоль


---

**Примечания:**
- Все пути к файлам в документации относительны от корня проекта
