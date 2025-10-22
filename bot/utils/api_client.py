"""
Клиент для работы с API Log Analyzer
"""
import httpx
from typing import Optional, Dict, Any
from config.config import get_secret_key, get_api_base_url, get_api_timeout
from utils.api_signature import create_api_signature


class APIClient:
    """Клиент для работы с Log Analyzer API"""

    def __init__(self):
        self.base_url = get_api_base_url()
        self.secret_key = get_secret_key()
        self.timeout = get_api_timeout()

    def _create_headers(self, user_id: int) -> Dict[str, str]:
        """
        Создает заголовки с подписью для запроса

        Args:
            user_id: Telegram user ID

        Returns:
            Dict с заголовками
        """
        # Получаем подпись и возвращаем заголовки
        return create_api_signature(user_id, self.secret_key)

    async def analyze_logs(
        self,
        user_id: int,
        log_file_path: str,
        csv_file_path: Optional[str] = None,
        output_format: str = "json"
    ) -> Dict[str, Any]:
        """
        Отправляет лог-файл на анализ

        Args:
            user_id: Telegram user ID
            log_file_path: Путь к лог-файлу или ZIP архиву
            csv_file_path: Путь к CSV файлу с правилами (опционально для ZIP)
            output_format: Формат вывода ("json", "csv" или "xlsx")

        Returns:
            Dict с результатами анализа или bytes для xlsx

        Raises:
            httpx.HTTPStatusError: При ошибке API
        """
        headers = self._create_headers(user_id)

        async with httpx.AsyncClient(timeout=float(self.timeout)) as client:
            files = {}

            # Открываем лог-файл
            with open(log_file_path, "rb") as log_file:
                files["log_files"] = (
                    log_file_path.split("\\")[-1],
                    log_file.read(),
                    "application/octet-stream"
                )

            # Добавляем CSV если указан
            if csv_file_path:
                with open(csv_file_path, "rb") as csv_file:
                    files["csv_file"] = (
                        csv_file_path.split("\\")[-1],
                        csv_file.read(),
                        "text/csv"
                    )

            # Параметры запроса
            params = {"output_format": output_format}

            # Отправляем запрос
            response = await client.post(
                f"{self.base_url}/api/v1/analyze",
                headers=headers,
                files=files,
                params=params
            )

            # Проверяем статус
            response.raise_for_status()

            if output_format == "json":
                return response.json()
            elif output_format == "xlsx":
                # Для XLSX возвращаем байты файла
                return {"xlsx_content": response.content}
            else:
                # Для CSV возвращаем текст
                return {"csv_content": response.text}

    async def health_check(self) -> Dict[str, Any]:
        """
        Проверка здоровья API

        Returns:
            Dict со статусом
        """
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{self.base_url}/api/v1/health")
            response.raise_for_status()
            return response.json()


# Пример использования в handlers
"""
from bot.utils.api_client import APIClient

api_client = APIClient()

async def handle_log_analysis(message, user_id: int, log_path: str, csv_path: str):
    try:
        # Отправляем на анализ
        result = await api_client.analyze_logs(
            user_id=user_id,
            log_file_path=log_path,
            csv_file_path=csv_path,
            output_format="json"
        )

        # Обрабатываем результат
        await message.answer(f"✅ Анализ завершен!")
        await message.answer(f"Обработано файлов: {result['total_files_processed']}")
        await message.answer(f"Время обработки: {result['processing_time_seconds']}с")

        for file_result in result['results']:
            await message.answer(
                f"📄 {file_result['file_name']}\\n"
                f"Всего строк: {file_result['total_lines']}\\n"
                f"Проблем: {len(file_result['problems_found'])}\\n"
                f"Аномалий: {len(file_result['anomalies_found'])}\\n\\n"
                f"{file_result['summary']}"
            )

    except httpx.HTTPStatusError as e:
        await message.answer(f"❌ Ошибка API: {e.response.status_code} - {e.response.text}")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")
"""
