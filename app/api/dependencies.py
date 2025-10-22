import hmac
import hashlib
import time
from typing import Set
from fastapi import Header, HTTPException, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.services.user_service import check_user_exists
from app.core.config import settings

# In-memory хранилище использованных nonce
used_nonces: Set[str] = set()
MAX_NONCE_CACHE = 10000  # Максимум nonce в памяти


async def verify_telegram_user(
    x_telegram_user_id: int = Header(..., alias="X-Telegram-User-Id"),
    x_timestamp: str = Header(..., alias="X-Timestamp"),
    x_signature: str = Header(..., alias="X-Signature"),
    db: Session = Depends(get_db)
) -> int:
    print(x_telegram_user_id)
    print(x_timestamp)
    print(x_signature)
    """
    Проверка подписи запроса от бота и существования пользователя.

    Args:
        x_telegram_user_id: Telegram user ID из заголовка
        x_timestamp: Unix timestamp запроса
        x_signature: HMAC подпись запроса
        db: Сессия базы данных

    Returns:
        Telegram user ID если авторизован

    Raises:
        HTTPException: Если подпись невалидна или пользователь не авторизован
    """
    # Проверка времени запроса (защита от replay атак)
    try:
        timestamp = int(x_timestamp)
        current_time = int(time.time())
        time_diff = abs(current_time - timestamp)

        # Строгая проверка: запросы старше 60 секунд отклоняются
        if time_diff > 60:  # 1 минута
            raise HTTPException(
                status_code=403,
                detail=f"Запрос устарел"
            )
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="Невалидный timestamp"
        )

    # Проверка подписи
    message = f"{x_telegram_user_id}:{x_timestamp}"
    expected_signature = hmac.new(
        settings.bot_secret_key.encode(),
        message.encode(),
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, x_signature):
        raise HTTPException(
            status_code=403,
            detail="Невалидная подпись запроса"
        )

    # Защита от replay атак: проверка nonce (одноразовый токен)
    nonce = f"{x_telegram_user_id}:{x_timestamp}"
    if nonce in used_nonces:
        raise HTTPException(
            status_code=403,
            detail="Этот запрос уже был использован (replay attack detected)"
        )

    # Добавляем nonce в использованные
    used_nonces.add(nonce)

    # Ограничиваем размер кеша
    if len(used_nonces) > MAX_NONCE_CACHE:
        # Удаляем половину старых записей
        to_remove = list(used_nonces)[:MAX_NONCE_CACHE // 2]
        for old_nonce in to_remove:
            used_nonces.discard(old_nonce)

    # Проверка что пользователь в БД
    user_exists = await check_user_exists(db, x_telegram_user_id)
    if not user_exists:
        raise HTTPException(
            status_code=403,
            detail="Пользователь не авторизован. Обратитесь к администратору."
        )

    return x_telegram_user_id
