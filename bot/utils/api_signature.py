"""
Утилиты для создания HMAC подписи для запросов к API
"""
import hmac
import hashlib
import time
from typing import Dict


def create_api_signature(user_id: int, secret_key: str) -> Dict[str, str]:
    """
    Создает HMAC-SHA256 подпись для запроса к API.

    Args:
        user_id: Telegram user ID
        secret_key: Секретный ключ для подписи (BOT_SECRET_KEY из .env)

    Returns:
        Dict с заголовками для запроса:
        - X-Telegram-User-Id
        - X-Timestamp
        - X-Signature

    Example:
        >>> headers = create_api_signature(123456789, "my-secret-key")
        >>> # Используем в запросе:
        >>> async with httpx.AsyncClient() as client:
        >>>     response = await client.post(
        >>>         "http://api/v1/analyze",
        >>>         headers=headers,
        >>>         files={"log_files": open("app.log", "rb")}
        >>>     )
    """
    # Получаем текущий timestamp
    timestamp = str(int(time.time()))

    # Создаем сообщение для подписи
    message = f"{user_id}:{timestamp}"

    # Вычисляем HMAC-SHA256
    signature = hmac.new(
        secret_key.encode(),
        message.encode(),
        hashlib.sha256
    ).hexdigest()

    # Возвращаем заголовки
    return {
        "X-Telegram-User-Id": str(user_id),
        "X-Timestamp": timestamp,
        "X-Signature": signature
    }


# Пример использования в боте
if __name__ == "__main__":
    # Тестовый пример
    user_id = 123456789
    secret_key = "test-secret-key"

    headers = create_api_signature(user_id, secret_key)

    print("Заголовки для API запроса:")
    for key, value in headers.items():
        print(f"{key}: {value}")

    # Пример полного запроса:
    print("\n# Пример использования в боте:")
    print("""
import httpx
from bot.config.config import settings
from bot.utils.api_signature import create_api_signature

async def send_logs_to_api(user_id: int, log_file_path: str, csv_file_path: str):
    # Создаем подпись
    headers = create_api_signature(user_id, settings.bot_secret_key)

    # Добавляем bot_id
    headers["X-Telegram-Bot-Id"] = str(settings.telegram_bot_id)

    # Отправляем запрос
    async with httpx.AsyncClient(timeout=300.0) as client:
        with open(log_file_path, "rb") as log_file, \\
             open(csv_file_path, "rb") as csv_file:

            files = {
                "log_files": (log_file_path, log_file, "application/octet-stream"),
                "csv_file": (csv_file_path, csv_file, "text/csv")
            }

            response = await client.post(
                f"{settings.api_base_url}/api/v1/analyze",
                headers=headers,
                files=files,
                params={"output_format": "json"}
            )

            if response.status_code == 200:
                return response.json()
            else:
                raise Exception(f"API Error: {response.status_code} - {response.text}")
    """)
