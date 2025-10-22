"""
Сервис для обработки анализа лог-файлов
"""
import os
import tempfile
from typing import List, Tuple
from fastapi import UploadFile, HTTPException
from fastapi.responses import StreamingResponse, FileResponse
import csv
import io

from app.services.log_analyzer import LogAnalyzer
from app.services import file_handler
from app.schemas.analyze import AnalysisResponse, LogAnalysisResult, OutputFormat
from app.core.config import settings


class AnalysisService:
    """Сервис для обработки анализа логов"""

    @staticmethod
    async def process_log_files(
        log_files: List[UploadFile],
        csv_file: UploadFile = None
    ) -> Tuple[List[str], str, List[str]]:
        """
        Обработка загруженных файлов

        Args:
            log_files: Список лог-файлов или ZIP архив
            csv_file: CSV файл с правилами (опционально)

        Returns:
            Tuple[log_file_paths, csv_path, temp_files]
        """
        temp_files = []
        log_file_paths = []
        csv_path = None

        # Проверяем, является ли первый файл ZIP архивом
        is_zip = len(log_files) == 1 and file_handler.is_zip_file(log_files[0].filename)

        if is_zip:
            # Обработка ZIP архива
            await file_handler.validate_file_size(log_files[0])
            zip_path = await file_handler.save_upload_file_tmp(log_files[0])
            temp_files.append(zip_path)

            # Распаковываем архив
            extracted_logs, extracted_csv = await file_handler.extract_zip_archive(zip_path)

            # Разделяем пути логов и директорию для очистки
            extract_dir = extracted_logs[-1] if extracted_logs else None
            log_file_paths = extracted_logs[:-1] if len(extracted_logs) > 1 else []

            if extract_dir:
                temp_files.append(extract_dir)

            # Используем CSV из архива или загруженный отдельно
            if extracted_csv:
                csv_path = extracted_csv
            elif csv_file:
                await file_handler.validate_file_size(csv_file)
                csv_path = await file_handler.save_upload_file_tmp(csv_file)
                temp_files.append(csv_path)
            else:
                raise HTTPException(
                    status_code=400,
                    detail="CSV файл не найден ни в архиве, ни в загруженных файлах"
                )

            # Проверяем, что есть лог-файлы
            if not log_file_paths:
                raise HTTPException(
                    status_code=400,
                    detail="В архиве не найдено лог-файлов (.log или .txt)"
                )

        else:
            # Обработка отдельных файлов
            if not csv_file:
                raise HTTPException(
                    status_code=400,
                    detail="CSV файл обязателен при загрузке отдельных лог-файлов"
                )

            # Валидация размеров файлов
            await file_handler.validate_file_size(csv_file)
            for log_file in log_files:
                await file_handler.validate_file_size(log_file)

            # Сохраняем CSV файл временно
            csv_path = await file_handler.save_upload_file_tmp(csv_file)
            temp_files.append(csv_path)

            # Сохраняем лог-файлы
            for log_file in log_files:
                log_path = await file_handler.save_upload_file_tmp(log_file)
                temp_files.append(log_path)
                log_file_paths.append(log_path)

        return log_file_paths, csv_path, temp_files

    @staticmethod
    async def analyze_logs(
        log_file_paths: List[str],
        csv_path: str,
        log_files: List[UploadFile] = None,
        is_zip: bool = False
    ) -> Tuple[List[LogAnalysisResult], LogAnalyzer]:
        """
        Анализ лог-файлов

        Args:
            log_file_paths: Пути к лог-файлам
            csv_path: Путь к CSV файлу
            log_files: Оригинальные UploadFile объекты (для не-ZIP)
            is_zip: Флаг ZIP архива

        Returns:
            Tuple[Список результатов анализа, Анализатор]
        """
        # Читаем данные классификации из CSV
        classification_data = file_handler.read_csv_file(csv_path)

        # Инициализируем анализатор с данными классификации
        analyzer = LogAnalyzer(classification_data)

        # Загружаем все лог-файлы для анализа вместе (как в predict.py)
        log_files_data = []

        if is_zip:
            # Для ZIP архива используем пути файлов
            for log_path in log_file_paths:
                log_lines = file_handler.read_log_file(log_path)
                file_name = log_path.split(os.sep)[-1]
                log_files_data.append((file_name, log_lines))
        else:
            # Для отдельных файлов используем UploadFile объекты
            for i, log_file in enumerate(log_files):
                log_lines = file_handler.read_log_file(log_file_paths[i])
                log_files_data.append((log_file.filename, log_lines))

        # Анализируем все логи вместе (как в predict.py)
        raw_results = await analyzer.analyze_all_logs(log_files_data)

        # Формируем результаты для каждого файла отдельно (для JSON ответа)
        results: List[LogAnalysisResult] = []
        file_results_map = {}

        for r in raw_results:
            fname = r.get("file_name", "Unknown")
            if fname not in file_results_map:
                file_results_map[fname] = {
                    "problems": [],
                    "anomalies": []
                }

            if r['problem_id'] != "Unknown":
                file_results_map[fname]["problems"].append({
                    "problem_id": r['problem_id'],
                    "line_number": r['line_number'],
                    "line_content": r['line_content'],
                    "severity": "high"
                })

            if r['anomaly_id'] != "Unknown":
                file_results_map[fname]["anomalies"].append({
                    "anomaly_id": r['anomaly_id'],
                    "line_number": r['line_number'],
                    "line_content": r['line_content']
                })

        # Создаем LogAnalysisResult для каждого файла
        for file_name, log_lines in log_files_data:
            problems = file_results_map.get(file_name, {}).get("problems", [])
            anomalies = file_results_map.get(file_name, {}).get("anomalies", [])

            result = LogAnalysisResult(
                file_name=file_name,
                total_lines=len(log_lines),
                problems_found=problems,
                anomalies_found=anomalies,
                summary=f"Обнаружено {len(problems)} проблем и {len(anomalies)} аномалий"
            )
            results.append(result)

        return results, analyzer

    @staticmethod
    def generate_csv_response(analysis_response: AnalysisResponse) -> StreamingResponse:
        """Генерация CSV ответа из результатов анализа"""
        output = io.StringIO()
        writer = csv.writer(output)

        # Записываем заголовок
        writer.writerow([
            "Имя файла",
            "Всего строк",
            "Кол-во проблем",
            "Кол-во аномалий",
            "Сводка"
        ])

        # Записываем строки данных
        for result in analysis_response.results:
            writer.writerow([
                result.file_name,
                result.total_lines,
                len(result.problems_found),
                len(result.anomalies_found),
                result.summary
            ])

        # Добавляем итоговую строку
        writer.writerow([])
        writer.writerow([
            "Всего обработано файлов",
            analysis_response.total_files_processed,
            "",
            "",
            f"Время обработки: {analysis_response.processing_time_seconds}с"
        ])

        output.seek(0)

        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={
                "Content-Disposition": "attachment; filename=analysis_results.csv"
            }
        )

    @staticmethod
    def generate_xlsx_response(analyzer: LogAnalyzer) -> FileResponse:
        """Генерация XLSX ответа в формате predict.py"""
        # Создаем временный файл для XLSX
        os.makedirs(settings.temp_dir, exist_ok=True)
        temp_xlsx = tempfile.NamedTemporaryFile(
            delete=False,
            dir=settings.temp_dir,
            suffix='.xlsx'
        )
        temp_xlsx.close()

        # Используем сырые результаты из анализатора (как в predict.py)
        raw_results = analyzer._raw_results

        # Генерируем XLSX используя метод анализатора
        analyzer.generate_xlsx_report(raw_results, temp_xlsx.name)

        return FileResponse(
            path=temp_xlsx.name,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": "attachment; filename=detected_anomalies.xlsx"
            },
            background=None
        )
