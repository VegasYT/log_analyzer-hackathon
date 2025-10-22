import sys
import asyncio
from pathlib import Path

# Добавляем корень проекта в Python path
sys.path.append(str(Path(__file__).parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.core.config import settings
from app.db.database import init_db
from app.api import analyze_router, websocket_router
from app.utils.background_tasks import start_background_tasks


@asynccontextmanager
async def lifespan(app: FastAPI):
    """События запуска и остановки приложения"""
    # Запуск: применение миграций Alembic
    # Для автоматического применения миграций при запуске, раскомментируйте:
    # from alembic.config import Config
    # from alembic import command
    # alembic_cfg = Config("alembic.ini")
    # command.upgrade(alembic_cfg, "head")

    # Или используйте старый способ (не рекомендуется с Alembic):
    init_db()
    print("База данных инициализирована")

    # Запускаем фоновые задачи
    asyncio.create_task(start_background_tasks())

    yield
    # Остановка: очистка ресурсов если необходимо
    print("Остановка приложения...")


# Создаем FastAPI приложение
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description="API для анализа лог-файлов и обнаружения проблем/аномалий",
    lifespan=lifespan
)

# Добавляем CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Подключаем роутеры
app.include_router(analyze_router)
app.include_router(websocket_router)


@app.get("/")
async def root():
    """Корневой endpoint"""
    return {
        "message": "Добро пожаловать в Log Analyzer API",
        "version": settings.api_version,
        "docs": "/docs",
        "health": "/api/v1/health",
        "websocket": "/ws/anomalies"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
