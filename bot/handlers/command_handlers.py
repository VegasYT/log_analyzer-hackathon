from aiogram import Bot, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message
from aiogram.fsm.context import FSMContext

from states.main_state import ClientState
from keyboards import main_keyboard


dp = Router()

@dp.message(CommandStart())
async def start_command(message: Message, bot: Bot):
    await bot.send_message(
    message.from_user.id,
    (
        "👋 *Привет\!* Я — бот для обработки логов\.\n\n"
        "📩 Просто *отправь мне лог\-файлы*, и я помогу тебе их проанализировать:\n"
        "• найду аномалии,\n"
        "• выделю критические ошибки,\n"
        "• помогу понять, что пошло не так\.\n\n"
        "⚙️ А ещё я могу показывать *аномалии в реальном времени* прямо с сервера\!\n\n"
        "💡 _Начни с отправки файла или подключись к потоку логов\._"
    ),
    parse_mode="MarkdownV2",
    reply_markup=main_keyboard.main_keyboard(),
)

@dp.message(Command(commands=["send_logs"]))
async def send_logs_command(message: Message, bot: Bot, state: FSMContext):
    await state.set_state(ClientState.sending_log_file)
    await bot.send_message(
        message.from_user.id,
        "📤 Пожалуйста, отправь мне лог-файлы в формате .log или .txt, и я помогу тебе его проанализировать.",
        reply_markup=main_keyboard.cancel_keyboard(),
    )