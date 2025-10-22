# 🚀 Log Analyzer API

FastAPI-based RESTful API для анализа лог-файлов с использованием машинного обучения (TF-IDF, cosine similarity).

## 🏗️ Архитектура

```
app/
├── api/                          # API Layer
│   ├── routes/
│   │   ├── analyze.py            # Endpoints для анализа логов
│   │   └── websocket.py          # WebSocket endpoint для real-time аномалий
│   └── dependencies.py           # Dependency injection (HMAC auth)
│
├── core/
│   └── config.py                 # Конфигурация (pydantic-settings)
│
├── db/                           # Database Layer
│   ├── database.py               # SQLAlchemy настройка
│   └── models.py                 # ORM модели (User)
│
├── schemas/                      # Data Transfer Objects
│   ├── analyze.py                # Схемы для анализа
│   └── user.py                   # Схемы для пользователей
│
├── services/                     # Business Logic Layer
│   ├── analysis_service.py       # Оркестратор анализа
│   ├── log_analyzer.py           # ML анализ (TF-IDF)
│   ├── file_handler.py           # Обработка файлов
│   └── user_service.py           # Работа с пользователями
│
├── utils/
│   └── background_tasks.py       # Фоновые задачи (real-time мониторинг)
│
└── main.py                       # Точка входа
```

### Слои приложения

1. **API Layer** (`api/`): HTTP endpoints, валидация запросов
2. **Business Logic** (`services/`): Основная логика анализа
3. **Data Layer** (`db/`): Работа с базой данных
4. **DTOs** (`schemas/`): Pydantic модели для валидации

## 🔧 Установка

```bash
# Из корня проекта
pip install -r requirements.txt

# Инициализация БД (автоматически при первом запуске)
python app/main.py
```

## ⚙️ Конфигурация

### Переменные окружения (`.env`)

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
BOT_SECRET_KEY=your-super-secret-key-for-hmac-signature
```

### Конфигурация загружается через Pydantic Settings

См. `app/core/config.py:5`:

```python
class Settings(BaseSettings):
    database_url: str = "sqlite:///./database.db"
    bot_secret_key: str  # Обязательный параметр
    api_title: str = "Log Analyzer API"
    api_version: str = "1.0.0"
    max_file_size_mb: int = 100
    temp_dir: str = "./temp"
    secret_key: str = "change-me-in-production"

    class Config:
        env_file = ".env"
```

## 📡 API Endpoints

### `POST /api/v1/analyze`

Анализ лог-файлов с использованием ML.

**Request:**

```http
POST /api/v1/analyze?output_format=json HTTP/1.1
Host: localhost:8000
X-Telegram-User-Id: 123456789
X-Timestamp: 1704902400
X-Signature: abc123...
Content-Type: multipart/form-data

--boundary
Content-Disposition: form-data; name="log_files"; filename="app.log"

[лог-файл содержимое]
--boundary
Content-Disposition: form-data; name="csv_file"; filename="rules.csv"

[CSV правила]
--boundary--
```

**Query Parameters:**
- `output_format` (optional): `json` (default), `csv`, `xlsx`

**Form Data:**
- `log_files`: Один или несколько лог-файлов, или ZIP архив
- `csv_file`: CSV файл с правилами (опционально для ZIP, обязательно для отдельных файлов)

**Response (JSON):**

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

**Response (CSV):**

```csv
Имя файла,Всего строк,Кол-во проблем,Кол-во аномалий,Сводка
app.log,1500,5,3,"Обнаружено 5 проблем и 3 аномалий из 150 предупреждений"

Всего обработано файлов,1,,,Время обработки: 2.45с
```

**Response (XLSX):**

Файл `detected_anomalies.xlsx` с колонками:
- `Case_ID`: ID кейса (всегда 1)
- `Anomaly_ID`: ID аномалии
- `Problem_ID`: ID проблемы
- `Log_File`: Имя лог-файла
- `Line_Num`: Номер строки
- `Log_Text`: Содержимое строки

**Errors:**

| Код | Описание |
|-----|----------|
| 400 | Неверный формат файлов или отсутствует CSV |
| 403 | Невалидная подпись или пользователь не авторизован |
| 413 | Файл превышает максимальный размер |
| 500 | Внутренняя ошибка сервера |

### `GET /api/v1/health`

Проверка здоровья API.

**Response:**
```json
{
  "status": "ok",
  "message": "Log Analyzer API работает"
}
```

### `GET /`

Корневой endpoint с информацией об API.

**Response:**
```json
{
  "message": "Добро пожаловать в Log Analyzer API",
  "version": "1.0.0",
  "docs": "/docs",
  "health": "/api/v1/health",
  "websocket": "/ws/anomalies"
}
```

### `WebSocket /ws/anomalies`

WebSocket endpoint для получения real-time уведомлений об аномалиях.

**Использование:**
```python
import websockets
import asyncio

async def connect():
    async with websockets.connect("ws://localhost:8000/ws/anomalies") as ws:
        while True:
            message = await ws.recv()
            print(f"Аномалия: {message}")

asyncio.run(connect())
```

## 🔐 Аутентификация

API использует **HMAC-SHA256** аутентификацию с защитой от replay атак.

### Процесс аутентификации

См. `app/api/dependencies.py:16`:

1. **Создание подписи** (клиент):
   ```python
   import hmac
   import hashlib
   import time

   user_id = 123456789
   timestamp = str(int(time.time()))
   secret_key = "your-secret-key"

   message = f"{user_id}:{timestamp}"
   signature = hmac.new(
       secret_key.encode(),
       message.encode(),
       hashlib.sha256
   ).hexdigest()
   ```

2. **Отправка заголовков**:
   ```http
   X-Telegram-User-Id: 123456789
   X-Timestamp: 1704902400
   X-Signature: abc123...
   ```

3. **Проверка на сервере**:
   - ✅ Timestamp валидация (максимум 60 секунд разница)
   - ✅ HMAC подпись проверка
   - ✅ Nonce проверка (защита от replay)
   - ✅ Пользователь существует в БД

### Защита от Replay атак

См. `app/api/dependencies.py:72`:

```python
# In-memory хранилище использованных nonce
used_nonces: Set[str] = set()

# Проверка nonce
nonce = f"{user_id}:{timestamp}"
if nonce in used_nonces:
    raise HTTPException(status_code=403, detail="replay attack detected")

used_nonces.add(nonce)
```

**Механизмы защиты:**
1. **Timestamp window**: 60 секунд
2. **Nonce tracking**: каждый `user_id:timestamp` используется один раз
3. **Automatic cleanup**: кеш ограничен 10000 записями

## 🧠 Алгоритм анализа

### Обзор

Система использует **TF-IDF** (Term Frequency-Inverse Document Frequency) и **Cosine Similarity** для классификации логов.

См. `app/services/log_analyzer.py:12`

### Шаги анализа

#### 1. Подготовка TF-IDF (при инициализации)

```python
class LogAnalyzer:
    def __init__(self, classification_data: List[dict]):
        self.classification_data = classification_data
        self._prepare_tfidf()
```

- Создаются два TF-IDF векторизатора:
  - **Anomaly vectorizer**: для текстов аномалий
  - **Problem vectorizer**: для текстов проблем
- Строятся маппинги: `anomaly_text → problems`, `problem_id → problem_text`

#### 2. Парсинг логов

См. `app/services/log_analyzer.py:121`:

```python
def _parse_log_line(self, line: str) -> Dict[str, Any]:
    """Парсинг строки лога"""
    # Regex: 2024-01-10T12:30:00 ERROR component: message
    ts_re = re.compile(
        r'(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\s+'
        r'(?P<level>INFO|ERROR|WARNING)\s+'
        r'(?P<component>[^:]+):\s*(?P<msg>.*)'
    )
```

**Извлекается:**
- `timestamp` - ISO 8601 формат (2024-01-10T12:30:00)
- `level` - INFO / ERROR / WARNING
- `component` - название компонента (нормализуется в lower case)
- `message` - текст сообщения (нормализуется в lower case)

**Важно:** Анализируются только ERROR и WARNING строки. INFO игнорируется.

#### 3. Классификация WARNING (3-уровневая стратегия)

См. `app/services/log_analyzer.py:273-305`:

**Приоритет 1: Прямое совпадение (substring match)**
```python
for atext, rows in self.anomaly_to_problems.items():
    if atext and atext in warn_msg:
        candidate_rows.extend(rows)
direct_hit = len(candidate_rows) > 0
```
Если текст аномалии из CSV содержится в WARNING сообщении, все связанные проблемы становятся кандидатами.

**Приоритет 2: TF-IDF по аномалиям (если нет прямого совпадения)**
```python
if not direct_hit and self.vectorizer_anom is not None:
    warn_vec_an = self.vectorizer_anom.transform([warn_msg])
    sims = cosine_similarity(warn_vec_an, self.anom_vectors)[0]
    top_idx = np.argsort(sims)[-3:][::-1]  # Top 3 (TOPK_ANOM)
    for idx in top_idx:
        if sims[idx] >= 0.25:  # ANOM_SIM_THRESH
            a_text = self.all_anom_texts[idx]
            candidate_rows.extend(self.anomaly_to_problems.get(a_text, []))
```
Берутся топ-3 наиболее похожих аномалии с порогом similarity ≥ 0.25.

**Приоритет 3: Fallback на проблемы (если всё ещё нет кандидатов)**
```python
if not candidate_rows and self.vectorizer_prob:
    warn_vec_prob = self.vectorizer_prob.transform([warn_msg])
    sims = cosine_similarity(warn_vec_prob, self.prob_vectors)[0]
    topk = np.argsort(sims)[-3:][::-1]
    for idx in topk:
        if sims[idx] >= 0.12:  # TFIDF_PROB_THRESH
            pid = self.problem_ids[idx]
            candidate_rows.append({
                "anomaly_id": "Unknown",
                "problem_id": pid,
                "problem_text": self.problem_texts_map[pid]
            })
```
Если не найдено ни одной подходящей аномалии, ищем проблемы напрямую с порогом ≥ 0.12.

#### 4. Скоринг кандидатов

См. `app/services/log_analyzer.py:332-377`:

После получения кандидатов, они уникализируются и для каждого вычисляется score:

**Веса компонентов:**
```python
W_WARN_PROB = 0.45  # WARNING <-> Problem similarity
W_ERR_PROB = 0.35   # ERROR <-> Problem similarity
W_COMP = 0.10       # Component match (database, server, etc.)
W_TIME = 0.10       # Temporal proximity (exp(-diff/3600))
```

**Алгоритм скоринга:**

1. **Strong match** (problem_text полностью содержится в ERROR):
```python
if ptext in error_message:
    score = (0.45×sim_warn + 0.35×sim_err + 0.10×comp + 0.10×time) + 1.0
```

2. **Partial match** (problem_text частично в ERROR):
```python
if ptext in error_message:
    score = (0.45×sim_warn + 0.35×sim_err + 0.10×comp + 0.10×time) + 0.5
```

3. **Нет совпадения** (оценка по similarity):
```python
score = 0.45×sim_warn + 0.35×sim_err + 0.10×comp + 0.10×time
```

4. **Нет ERROR в логе** (только WARNING):
```python
score = sim_warn_prob
```

**Temporal proximity:** `exp(-time_diff_seconds / 3600)` - чем ближе WARNING к ERROR по времени, тем выше score.

#### 5. Выбор лучшего результата

См. `app/services/log_analyzer.py:379-394`:

Выбирается кандидат с максимальным score. Возвращается:

```python
{
    "anomaly_id": "A001",          # ID аномалии из CSV
    "problem_id": "P001",           # ID проблемы из CSV
    "line_number": 125,             # Номер строки ERROR (или WARNING если ERROR нет)
    "line_content": "2024-01-10...", # Содержимое ERROR строки
    "file_name": "app.log"          # Имя файла
}
```

**Важно:** Если найден связанный ERROR, в результате возвращается номер и содержимое **ERROR строки**, а не WARNING. Это ключевая особенность алгоритма - WARNING используется для поиска, но результат указывает на ERROR как источник проблемы.

### Формат CSV правил

```csv
id_аномалии,Аномалия,id_проблемы,Проблемы
A001,connection timeout,P001,database connection failure
A001,connection timeout,P002,network issue
A002,memory overflow,P003,memory leak detected
```

**Структура:**
- Одна аномалия → несколько проблем (one-to-many)
- Каждая строка = связь аномалия ↔ проблема

### Генерация отчетов

См. `app/services/log_analyzer.py:424-455`:

**Метод `generate_xlsx_report`:**
```python
def generate_xlsx_report(self, results: List[Dict], output_path: str, case_id: int = 1):
    xlsx_data = []
    for r in results:
        xlsx_data.append({
            "Case_ID": case_id,
            "Anomaly_ID": r.get("anomaly_id", "Unknown"),
            "Problem_ID": r.get("problem_id", "Unknown"),
            "Log_File": r.get("file_name", "Unknown"),
            "Line_Num": r.get("line_number", -1),
            "Log_Text": r.get("line_content", "")
        })

    df_out = pd.DataFrame(xlsx_data, columns=["Case_ID", "Anomaly_ID", "Problem_ID", "Log_File", "Line_Num", "Log_Text"])
    # Удаление дубликатов по ключевым полям
    df_out = df_out.drop_duplicates(subset=["Case_ID", "Anomaly_ID", "Problem_ID", "Log_File", "Line_Num"])
    df_out.to_excel(output_path, index=False)
```

**Форматы вывода:**
- **JSON** - `AnalysisResponse` (Pydantic) с `problems_found` и `anomalies_found`
- **CSV** - простая табличная форма
- **XLSX** - формат совместимый с predict.py, с удалением дубликатов

## 🗄️ База данных

### Модели

См. `app/db/models.py`:

```python
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(BigInteger, unique=True, index=True)
    username = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
```

### Инициализация

```python
# app/db/database.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)
```


## 🚀 Запуск

### Режим разработки

```bash
python app/main.py
```

## 📊 Мониторинг

### Логирование

FastAPI автоматически логирует все запросы через uvicorn:

```
INFO:     127.0.0.1:54321 - "POST /api/v1/analyze?output_format=json HTTP/1.1" 200 OK
```

### Health Check

```bash
curl http://localhost:8000/api/v1/health
```


## 📝 Примечания
- **File size limit** контролируется через `MAX_FILE_SIZE_MB` в `.env`