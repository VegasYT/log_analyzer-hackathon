import asyncio
import logging
import sys
import asyncio
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    List,
    Union
)

from aiogram import Bot, Dispatcher, BaseMiddleware
from aiogram.types import (
    Message,
    TelegramObject
)

from storage.storage import SQLiteStorage
from config.config import get_token

from handlers import message_handlers, command_handlers


DEFAULT_DELAY = 0.6


class MediaGroupMiddleware(BaseMiddleware):
    ALBUM_DATA: Dict[str, List[Message]] = {}

    def __init__(self, delay: Union[int, float] = DEFAULT_DELAY):
        self.delay = delay

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: Dict[str, Any],
    ) -> Any:
        if not event.media_group_id:
            return await handler(event, data)

        try:
            self.ALBUM_DATA[event.media_group_id].append(event)
            return
        except KeyError:
            self.ALBUM_DATA[event.media_group_id] = [event]
            await asyncio.sleep(self.delay)
            data["album"] = self.ALBUM_DATA.pop(event.media_group_id)

        return await handler(event, data)


async def main():
    token = get_token()
    bot = Bot(token=token)
    dp = Dispatcher(storage=SQLiteStorage('database.db'))
    
    dp.message.middleware(MediaGroupMiddleware())
    
    dp.include_routers(
        command_handlers.dp,
        message_handlers.dp,
    )

    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        logging.basicConfig(level=logging.INFO, stream=sys.stdout)
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Exit")