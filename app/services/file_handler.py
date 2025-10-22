import os
import tempfile
import csv
import zipfile
from typing import List, BinaryIO, Tuple
from pathlib import Path
from fastapi import UploadFile, HTTPException
from app.core.config import settings


async def validate_file_size(file: UploadFile) -> None:
    """Валидация размера загруженного файла"""
    # Читаем файл для проверки размера
    content = await file.read()
    size_mb = len(content) / (1024 * 1024)

    if size_mb > settings.max_file_size_mb:
        raise HTTPException(
            status_code=413,
            detail=f"Файл {file.filename} превышает максимальный размер {settings.max_file_size_mb}MB"
        )

    # Сбрасываем указатель файла
    await file.seek(0)


async def save_upload_file_tmp(upload_file: UploadFile) -> str:
    """Сохранить загруженный файл во временную директорию и вернуть путь"""
    try:
        # Убедимся что временная директория существует
        os.makedirs(settings.temp_dir, exist_ok=True)

        # Создаем временный файл
        suffix = os.path.splitext(upload_file.filename)[1]
        with tempfile.NamedTemporaryFile(
            delete=False,
            dir=settings.temp_dir,
            suffix=suffix
        ) as tmp_file:
            content = await upload_file.read()
            tmp_file.write(content)
            return tmp_file.name
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка сохранения файла: {str(e)}"
        )
    finally:
        await upload_file.seek(0)


async def cleanup_temp_files(file_paths: List[str]) -> None:
    """Удалить временные файлы и директории"""
    import shutil
    for file_path in file_paths:
        try:
            if os.path.exists(file_path):
                if os.path.isdir(file_path):
                    shutil.rmtree(file_path)
                else:
                    os.remove(file_path)
        except Exception as e:
            print(f"Предупреждение: Не удалось удалить временный файл {file_path}: {str(e)}")


def read_csv_file(file_path: str) -> List[dict]:
    """Прочитать CSV файл и вернуть список словарей"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            # Используем разделитель ';' как в predict.py
            reader = csv.DictReader(f, delimiter=';')
            return list(reader)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Ошибка чтения CSV файла: {str(e)}"
        )


def read_log_file(file_path: str) -> List[str]:
    """Прочитать лог-файл и вернуть список строк"""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.readlines()
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Ошибка чтения лог-файла: {str(e)}"
        )


async def extract_zip_archive(zip_path: str) -> Tuple[List[str], str]:
    """
    Распаковать ZIP архив и вернуть пути к лог-файлам и CSV файлу.

    Args:
        zip_path: Путь к ZIP архиву

    Returns:
        Tuple[List[str], str]: (список путей к лог-файлам, путь к CSV файлу или None)
    """
    try:
        # Создаем временную директорию для распаковки
        extract_dir = tempfile.mkdtemp(dir=settings.temp_dir)

        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # Проверка на безопасность (защита от path traversal)
            for member in zip_ref.namelist():
                member_path = Path(extract_dir) / member
                if not member_path.resolve().is_relative_to(Path(extract_dir).resolve()):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Небезопасный путь в архиве: {member}"
                    )

            # Распаковываем архив
            zip_ref.extractall(extract_dir)

        # Собираем все файлы из архива
        log_files = []
        csv_file = None

        for root, dirs, files in os.walk(extract_dir):
            for file in files:
                file_path = os.path.join(root, file)
                file_lower = file.lower()

                # Пропускаем системные файлы
                if file.startswith('.') or file.startswith('__'):
                    continue

                # Определяем тип файла
                if file_lower.endswith('.csv'):
                    if csv_file is None:
                        csv_file = file_path
                elif file_lower.endswith(('.log', '.txt')):
                    log_files.append(file_path)

        # Добавляем извлеченную директорию в список для очистки
        log_files.append(extract_dir)

        return log_files, csv_file

    except zipfile.BadZipFile:
        raise HTTPException(
            status_code=400,
            detail="Некорректный ZIP архив"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка распаковки архива: {str(e)}"
        )


def is_zip_file(filename: str) -> bool:
    """Проверить, является ли файл ZIP архивом"""
    return filename.lower().endswith('.zip')
