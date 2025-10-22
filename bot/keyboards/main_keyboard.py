from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove


def main_keyboard() -> ReplyKeyboardMarkup:
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📩Отправить лог-файлы"),
            ],
            [
                KeyboardButton(text="🤖Подключиться к потоку анномалий"),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    return keyboard

def cancel_keyboard() -> ReplyKeyboardMarkup:
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="❌Отмена"),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    return keyboard

def disconnect_keyboard() -> ReplyKeyboardMarkup:
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="❌Отключиться"),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    return keyboard