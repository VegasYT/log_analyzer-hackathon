import time
from typing import List
from fastapi import APIRouter, UploadFile, File, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from app.api.dependencies import verify_telegram_user
from app.db.database import get_db
from app.schemas.analyze import AnalysisResponse, OutputFormat
from app.services.analysis_service import AnalysisService
from app.services.realtime_log_service import RealtimeLogService
from app.services import file_handler

router = APIRouter(prefix="/api/v1", tags=["analyze"])


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_logs(
    log_files: List[UploadFile] = File(..., description="Лог-файлы для анализа или ZIP архив"),
    csv_file: UploadFile = File(None, description="CSV файл с правилами классификации (опционально, если есть в ZIP)"),
    output_format: OutputFormat = Query(OutputFormat.json, description="Формат вывода (json, csv или xlsx)"),
    # tg_user_id: int = Depends(verify_telegram_user)
):
    """
    Анализ лог-файлов используя правила классификации из CSV файла.

    - **log_files**: Один или несколько лог-файлов для анализа, или ZIP архив содержащий логи и CSV
    - **csv_file**: CSV файл содержащий правила классификации (опционально, если включен в ZIP)
    - **output_format**: Выбор между 'json', 'csv' или 'xlsx' форматом вывода

    Требуемые заголовки:
    - X-Telegram-User-Id: Telegram user ID
    - X-Timestamp: Unix timestamp запроса
    - X-Signature: HMAC-SHA256 подпись (user_id:timestamp)
    """
    start_time = time.time()
    temp_files = []

    try:
        # Обработка файлов
        log_file_paths, csv_path, temp_files = await AnalysisService.process_log_files(
            log_files=log_files,
            csv_file=csv_file
        )

        # Определяем тип обработки (ZIP или отдельные файлы)
        is_zip = len(log_files) == 1 and file_handler.is_zip_file(log_files[0].filename)

        # Анализ логов
        results, analyzer = await AnalysisService.analyze_logs(
            log_file_paths=log_file_paths,
            csv_path=csv_path,
            log_files=log_files if not is_zip else None,
            is_zip=is_zip
        )

        # Вычисляем время обработки
        processing_time = time.time() - start_time

        # Создаем ответ
        analysis_response = AnalysisResponse(
            results=results,
            total_files_processed=len(log_files),
            processing_time_seconds=round(processing_time, 2)
        )

        # Возвращаем ответ на основе формата
        if output_format == OutputFormat.csv:
            return AnalysisService.generate_csv_response(analysis_response)
        elif output_format == OutputFormat.xlsx:
            return AnalysisService.generate_xlsx_response(analyzer)
        else:
            return analysis_response

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка обработки файлов: {str(e)}"
        )
    finally:
        # Очищаем временные файлы
        await file_handler.cleanup_temp_files(temp_files)


# @router.post("/analyze-realtime")
# async def analyze_realtime(
#     file_path: str = Query(..., description="Путь к лог-файлу для анализа"),
#     file_name: str = Query(..., description="Имя файла для идентификации"),
#     csv_file: UploadFile = File(..., description="CSV файл с правилами классификации"),
#     tg_user_id: int = Depends(verify_telegram_user),
#     db: Session = Depends(get_db)
# ):
#     """
#     Анализ новых записей в лог-файле в режиме реального времени.

#     Логика:
#     - Сохраняет WARNING логи за последние 4 часа в БД
#     - При появлении ERROR анализирует его с контекстом сохраненных WARNING
#     - Отслеживает позицию последнего прочитанного байта, чтобы не анализировать одни и те же строки повторно

#     Args:
#         file_path: Полный путь к лог-файлу на сервере
#         file_name: Уникальное имя файла для отслеживания позиции
#         csv_file: CSV файл с правилами классификации

#     Требуемые заголовки:
#     - X-Telegram-User-Id: Telegram user ID
#     - X-Timestamp: Unix timestamp запроса
#     - X-Signature: HMAC-SHA256 подпись (user_id:timestamp)
#     """
#     try:
#         # 1. Загружаем CSV классификацию (с правильным разделителем - точка с запятой)
#         csv_content = await csv_file.read()
#         import csv
#         import io

#         csv_reader = csv.DictReader(io.StringIO(csv_content.decode('utf-8')), delimiter=';')
#         classification_data = list(csv_reader)

#         # 2. Создаем анализатор
#         from app.services.log_analyzer import LogAnalyzer
#         analyzer = LogAnalyzer(classification_data)

#         # 3. Анализируем новые строки
#         result = await RealtimeLogService.analyze_realtime(
#             db=db,
#             file_path=file_path,
#             file_name=file_name,
#             analyzer=analyzer
#         )

#         return {
#             "status": "success",
#             "file_name": result["file_name"],
#             "new_lines_processed": result["new_lines_count"],
#             "warnings_saved": result["warnings_saved"],
#             "errors_analyzed": result["errors_analyzed"],
#             "analysis_results": result["results"]
#         }

#     except FileNotFoundError:
#         raise HTTPException(
#             status_code=404,
#             detail=f"Лог-файл не найден: {file_path}"
#         )
#     except Exception as e:
#         raise HTTPException(
#             status_code=500,
#             detail=f"Ошибка анализа в реальном времени: {str(e)}"
#         )


# @router.post("/cleanup-old-warnings")
# async def cleanup_old_warnings(
#     hours: int = Query(4, description="Удалить WARNING старше N часов"),
#     tg_user_id: int = Depends(verify_telegram_user),
#     db: Session = Depends(get_db)
# ):
#     """
#     Очистка старых WARNING логов из БД.

#     Рекомендуется запускать периодически (например, раз в час) через cron или scheduler.
#     """
#     try:
#         deleted_count = await RealtimeLogService.cleanup_old_warnings(db, hours)

#         return {
#             "status": "success",
#             "deleted_count": deleted_count,
#             "message": f"Удалено {deleted_count} WARNING старше {hours} часов"
#         }
#     except Exception as e:
#         raise HTTPException(
#             status_code=500,
#             detail=f"Ошибка очистки: {str(e)}"
#         )


@router.get("/health")
async def health_check():
    """Endpoint проверки здоровья"""
    return {"status": "ok", "message": "Log Analyzer API работает"}
