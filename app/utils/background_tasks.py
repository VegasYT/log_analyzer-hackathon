"""
Фоновые задачи для периодической очистки и обслуживания
"""
import asyncio
import json
import csv
import io
from pathlib import Path
from datetime import datetime
from typing import Dict, List
from sqlalchemy.orm import Session
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileModifiedEvent
from app.db.database import SessionLocal
from app.services.realtime_log_service import RealtimeLogService
from app.services.log_analyzer import LogAnalyzer
from app.services.websocket_manager import manager


async def cleanup_old_warnings_task(hours: int = 4, interval_seconds: int = 3600):
    """
    Периодическая задача для очистки старых WARNING логов

    Args:
        hours: Удалять WARNING старше N часов от самого нового лога (по умолчанию 4)
        interval_seconds: Интервал запуска в секундах (по умолчанию 3600 = 1 час)
    """
    while True:
        db: Session = SessionLocal()
        try:
            deleted_count = await RealtimeLogService.cleanup_old_warnings(db, hours)
            print(f"[{datetime.utcnow()}] Cleanup task: удалено {deleted_count} старых WARNING (> {hours}ч от новейшего лога)")
        except Exception as e:
            print(f"[{datetime.utcnow()}] Ошибка в cleanup task: {e}")
        finally:
            db.close()

        # Ждем до следующего запуска
        await asyncio.sleep(interval_seconds)


class LogFileEventHandler(FileSystemEventHandler):
    """Обработчик событий изменения файлов логов"""

    def __init__(self, file_path: str, file_name: str, analyzer: LogAnalyzer, loop: asyncio.AbstractEventLoop):
        """
        Инициализация обработчика

        Args:
            file_path: Путь к файлу лога
            file_name: Имя файла для идентификации
            analyzer: Экземпляр LogAnalyzer
            loop: Event loop для asyncio
        """
        super().__init__()
        self.file_path = Path(file_path).resolve()
        self.file_name = file_name
        self.analyzer = analyzer
        self.loop = loop
        self._processing = False

    def on_modified(self, event):
        """Вызывается при изменении файла"""
        # Проверяем, что это именно наш файл
        if event.is_directory or not isinstance(event, FileModifiedEvent):
            return

        event_path = Path(event.src_path).resolve()
        target_path = self.file_path.resolve()

        if event_path != target_path:
            return

        # Избегаем множественных вызовов
        if self._processing:
            return

        self._processing = True

        # Запускаем анализ в event loop
        asyncio.run_coroutine_threadsafe(
            self._analyze_file(),
            self.loop
        )

    async def _analyze_file(self):
        """Асинхронный анализ файла при изменении"""
        db: Session = SessionLocal()
        try:
            result = await RealtimeLogService.analyze_realtime(
                db=db,
                file_path=str(self.file_path),
                file_name=self.file_name,
                analyzer=self.analyzer,
                skip_error_analysis=False  # Анализируем новые ERROR в реальном времени
            )

            # Выводим результаты только если есть новые строки
            if result["new_lines_count"] > 0:
                print(f"\n📝 [{self.file_name}] Новых строк: {result['new_lines_count']}, "
                      f"WARNING: {result['warnings_saved']}, "
                      f"ERROR: {result['errors_analyzed']}")

                # Если есть результаты (ERROR или обновления) - обрабатываем их
                if result["results"]:
                    for idx, analysis in enumerate(result["results"], 1):
                        is_update = analysis.get('is_update', False)

                        if is_update:
                            # Это обновление анализа
                            print(f"\n   🔄 ОБНОВЛЕНИЕ #{idx}:")
                            print(f"   ├─ ERROR ID: {analysis.get('error_id', 'Unknown')[:8]}...")
                            print(f"   ├─ Файл: {analysis.get('warning_file_name', self.file_name)}")
                            print(f"   ├─ Старая уверенность: {analysis.get('old_confidence', 0):.2f}")
                            print(f"   ├─ Новая уверенность: {analysis.get('new_confidence', 0):.2f}")
                            print(f"   └─ Улучшение: +{analysis.get('improvement', 0):.2f}")
                        else:
                            # Это новый ERROR
                            print(f"\n   ERROR #{idx}:")
                            print(f"   ├─ Файл: {self.file_name}")
                            print(f"   ├─ Строка: {analysis.get('error_line_number')}")
                            print(f"   ├─ Текст: {analysis.get('error_line_content', '')[:80]}...")
                            print(f"   ├─ Anomaly ID: {analysis.get('anomaly_id')}")
                            print(f"   ├─ Problem ID: {analysis.get('problem_id')}")
                            print(f"   ├─ Confidence: {analysis.get('score', 0):.2f}")

                            if analysis.get('warning_line_number'):
                                warning_file = analysis.get('warning_file_name', 'Unknown')
                                print(f"   └─ Связанный WARNING из [{warning_file}] (строка {analysis.get('warning_line_number')})")
                                print(f"      {analysis.get('warning_line_content', '')[:70]}...")
                            else:
                                print(f"   └─ Связанный WARNING: не найден")

                        # 📡 Отправляем через WebSocket (и ERROR, и обновления)
                        # Пропускаем отправку если уверенность 0.00
                        confidence = analysis.get('score', 0) if not is_update else analysis.get('new_confidence', 0)

                        if confidence > 0.0:
                            try:
                                await manager.send_anomaly(
                                    file_name=self.file_name,
                                    analysis=analysis
                                )
                                print(f"   📡 Отправлено через WebSocket")
                            except Exception as ws_error:
                                print(f"   ❌ Ошибка отправки WebSocket: {ws_error}")
                        else:
                            print(f"   ⏭️  Пропущена отправка через WebSocket (confidence = 0.00)")

                elif result["warnings_saved"] > 0:
                    print(f"   ℹ️  Сохранено WARNING в БД для будущего анализа")

        except Exception as e:
            print(f"❌ [{self.file_name}] Ошибка анализа: {e}")
        finally:
            db.close()
            self._processing = False


async def monitor_logs_task():
    """
    Автоматический мониторинг лог-файлов при их изменении (используя watchdog)
    """
    # Загружаем конфигурацию
    config_path = Path("config/monitored_logs.json")

    if not config_path.exists():
        print(f"⚠️  Конфигурация не найдена: {config_path}")
        return

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    csv_file_path = config.get("csv_classification_file")
    monitored_files = config.get("monitored_files", [])

    # Преобразуем относительный путь CSV в абсолютный
    if csv_file_path:
        csv_path = Path(csv_file_path)
        if not csv_path.is_absolute():
            csv_path = Path.cwd() / csv_path
        csv_file_path = str(csv_path.resolve())

    # Проверяем наличие CSV файла
    if not csv_file_path or not Path(csv_file_path).exists():
        print(f"⚠️  CSV файл не найден: {csv_file_path}")
        print("   Положите файл anomalies_problems.csv в app/logs/")
        return

    # Загружаем CSV один раз (с правильным разделителем - точка с запятой)
    try:
        with open(csv_file_path, "r", encoding="utf-8") as f:
            csv_reader = csv.DictReader(f, delimiter=';')
            classification_data = list(csv_reader)

        analyzer = LogAnalyzer(classification_data)
        print(f"✅ CSV классификация загружена: {len(classification_data)} правил")
    except Exception as e:
        print(f"❌ Ошибка загрузки CSV: {e}")
        return

    # Фильтруем только включенные файлы
    enabled_files = [f for f in monitored_files if f.get("enabled", True)]

    if not enabled_files:
        print("⚠️  Нет включенных файлов для мониторинга")
        return

    print(f"🔍 Начат мониторинг {len(enabled_files)} файлов (при изменении)")

    # Первичная загрузка: обрабатываем существующие логи без анализа ERROR
    print(f"📥 Первичная загрузка логов (только WARNING)...")
    db: Session = SessionLocal()
    try:
        for file_config in enabled_files:
            file_path = Path(file_config["file_path"])
            if not file_path.is_absolute():
                file_path = Path.cwd() / file_path
            file_path = file_path.resolve()
            file_name = file_config["file_name"]

            if file_path.exists():
                result = await RealtimeLogService.analyze_realtime(
                    db=db,
                    file_path=str(file_path),
                    file_name=file_name,
                    analyzer=analyzer,
                    skip_error_analysis=True  # Пропускаем анализ старых ERROR
                )
                if result["new_lines_count"] > 0:
                    print(f"   ✅ [{file_name}] Обработано: {result['new_lines_count']} строк, "
                          f"сохранено {result['warnings_saved']} WARNING")

        # 🧹 НЕМЕДЛЕННЫЙ CLEANUP после первичной загрузки
        # Удаляем WARNING старше 4 часов от самого нового лога
        print(f"\n🧹 Очистка старых WARNING после первичной загрузки...")
        deleted_count = await RealtimeLogService.cleanup_old_warnings(db, hours=4)
        if deleted_count > 0:
            print(f"   ✅ Удалено {deleted_count} старых WARNING (> 4ч от новейшего лога)")
        else:
            print(f"   ℹ️  Нечего удалять (все WARNING актуальны)")

    except Exception as e:
        print(f"❌ Ошибка первичной загрузки: {e}")
    finally:
        db.close()

    print(f"✅ Первичная загрузка завершена\n")

    # Создаем Observer для мониторинга файлов
    observer = Observer()
    loop = asyncio.get_event_loop()

    # Группируем файлы по директориям
    directories = {}
    for file_config in enabled_files:
        # Преобразуем относительный путь в абсолютный
        file_path = Path(file_config["file_path"])
        if not file_path.is_absolute():
            file_path = Path.cwd() / file_path

        file_path = file_path.resolve()
        file_name = file_config["file_name"]

        if not file_path.exists():
            print(f"⚠️  Файл не найден: {file_path}")
            continue

        directory = str(file_path.parent)

        if directory not in directories:
            directories[directory] = []

        directories[directory].append({
            "path": str(file_path),
            "name": file_name
        })

        print(f"   - {file_name}: {file_path}")

    # Настраиваем обработчики для каждой директории
    for directory, files in directories.items():
        for file_info in files:
            event_handler = LogFileEventHandler(
                file_path=file_info["path"],
                file_name=file_info["name"],
                analyzer=analyzer,
                loop=loop
            )
            observer.schedule(event_handler, directory, recursive=False)

    # Запускаем observer
    observer.start()
    print("✅ Мониторинг файлов запущен (watchdog)")

    try:
        # Держим задачу активной
        while True:
            await asyncio.sleep(1)
    except Exception as e:
        print(f"❌ Ошибка в monitor_logs_task: {e}")
    finally:
        observer.stop()
        observer.join()
        print("🛑 Мониторинг файлов остановлен")


async def close_expired_errors_task(interval_seconds: int = 1800):
    """
    Периодическая задача для закрытия просроченных monitored_errors

    Args:
        interval_seconds: Интервал запуска в секундах (по умолчанию 1800 = 30 минут)
    """
    while True:
        db: Session = SessionLocal()
        try:
            expired_errors = await RealtimeLogService.close_expired_monitored_errors(db)

            if expired_errors:
                print(f"[{datetime.utcnow()}] Закрыто {len(expired_errors)} просроченных monitored_errors")

                # Отправляем уведомления о закрытии мониторинга
                for error in expired_errors:
                    try:
                        await manager.send_monitoring_closed(
                            file_name=error.file_name,
                            error_id=error.error_id,
                            error_timestamp=error.error_timestamp,
                            final_confidence=error.best_confidence,
                            anomaly_id=error.best_anomaly_id or "Unknown",
                            problem_id=error.best_problem_id or "Unknown"
                        )
                        print(f"   📡 Отправлено уведомление о закрытии для ERROR ID {error.error_id[:8]}...")
                    except Exception as ws_error:
                        print(f"   ❌ Ошибка отправки WebSocket: {ws_error}")

        except Exception as e:
            print(f"[{datetime.utcnow()}] Ошибка в close_expired_errors_task: {e}")
        finally:
            db.close()

        # Ждем до следующего запуска
        await asyncio.sleep(interval_seconds)


async def start_background_tasks():
    """
    Запуск всех фоновых задач
    """
    # 1. Очистка старых WARNING каждый час
    asyncio.create_task(cleanup_old_warnings_task(hours=4, interval_seconds=3600))

    # 2. Мониторинг логов при изменении файлов (watchdog)
    asyncio.create_task(monitor_logs_task())

    # 3. Закрытие просроченных monitored_errors каждые 30 минут
    asyncio.create_task(close_expired_errors_task(interval_seconds=1800))

    print("✅ Фоновые задачи запущены:")
    print("   - cleanup_old_warnings_task (каждый час)")
    print("   - monitor_logs_task (при изменении файлов)")
    print("   - close_expired_errors_task (каждые 30 минут)")
