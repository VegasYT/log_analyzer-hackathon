import os
import zipfile
import asyncio
import sqlite3
import websockets
import json
from typing import List

from aiogram import Bot, Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    Document
)
from aiogram.fsm.context import FSMContext

from states.main_state import ClientState
from keyboards import main_keyboard
from config.config import get_server_url
from utils.api_client import APIClient
import httpx


dp = Router()

active_users: set[int] = set()
log_stream_task: asyncio.Task | None = None
api_client = APIClient()


async def format_analysis_results(results_data: dict) -> str:
    """Форматирует результаты анализа для отправки пользователю"""
    output = f"📊 **Анализ завершен!**\n\n"
    output += f"⏱ Время обработки: {results_data['processing_time_seconds']} сек\n"
    output += f"📁 Обработано файлов: {results_data['total_files_processed']}\n\n"

    for result in results_data['results']:
        output += f"📄 **{result['file_name']}**\n"
        output += f"📝 Всего строк: {result['total_lines']}\n"
        output += f"⚠️ Проблем найдено: {len(result['problems_found'])}\n"
        output += f"🔍 Аномалий найдено: {len(result['anomalies_found'])}\n\n"

        if result['problems_found']:
            output += "**Найденные проблемы:**\n"
            for problem in result['problems_found'][:5]:  # Показываем первые 5
                output += f"  • {problem.get('description', 'Проблема')}\n"
            if len(result['problems_found']) > 5:
                output += f"  ... и еще {len(result['problems_found']) - 5}\n"
            output += "\n"

        if result['anomalies_found']:
            output += "**Найденные аномалии:**\n"
            for anomaly in result['anomalies_found'][:5]:  # Показываем первые 5
                output += f"  • {anomaly.get('description', 'Аномалия')}\n"
            if len(result['anomalies_found']) > 5:
                output += f"  ... и еще {len(result['anomalies_found']) - 5}\n"
            output += "\n"

        output += f"💬 **Сводка:** {result['summary']}\n"
        output += "─" * 40 + "\n\n"

    return output

async def restore_active_users(db_path: str):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT key, state FROM fsm_data")
    rows = cursor.fetchall()

    for key, state in rows:
        if state == ClientState.connecting_to_log_stream.state:
            try:
                _, user_id = key.split(":")
                active_users.add(int(user_id))
            except Exception:
                pass

    conn.close()

    print(f"♻️ Восстановлено {len(active_users)} активных пользователей")

def format_anomaly_message(data: dict) -> str:
    """
    Форматирует JSON сообщение об аномалии для Telegram

    Args:
        data: JSON данные об аномалии

    Returns:
        Отформатированная строка для Telegram
    """
    msg_type = data.get("type")

    if msg_type == "anomaly":
        anomaly_data = data.get("data", {})
        file_name = data.get("file_name", "Unknown")
        timestamp = data.get("timestamp", "")
        confidence = anomaly_data.get('score', 0)

        # Определяем уровень уверенности
        if confidence < 0.3:
            confidence_label = "⚠️ НИЗКАЯ"
            header_emoji = "🟡"
            header_text = "АНОМАЛИЯ ОБНАРУЖЕНА (Предварительный анализ)"
        elif confidence < 0.6:
            confidence_label = "📊 СРЕДНЯЯ"
            header_emoji = "🟠"
            header_text = "АНОМАЛИЯ ОБНАРУЖЕНА (Средняя уверенность)"
        else:
            confidence_label = "✅ ВЫСОКАЯ"
            header_emoji = "🟢"
            header_text = "АНОМАЛИЯ ОБНАРУЖЕНА (Высокая уверенность)"

        # Основное сообщение
        message = f"{header_emoji} <b>{header_text}</b>\n\n"
        message += f"📁 <b>Файл:</b> {file_name}\n"
        message += f"🕒 <b>Время:</b> {timestamp[:19]}\n"
        message += f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"

        # ERROR информация
        message += f"❌ <b>ERROR (строка {anomaly_data.get('error_line_number', 'N/A')}):</b>\n"
        error_content = anomaly_data.get('error_line_content', 'N/A')
        if len(error_content) > 150:
            error_content = error_content[:150] + "..."
        message += f"<code>{error_content}</code>\n\n"

        # WARNING информация (если есть)
        if anomaly_data.get('warning_line_number'):
            warning_file = anomaly_data.get('warning_file_name', 'Unknown')
            message += f"⚠️ <b>Связанный WARNING из [{warning_file}] (строка {anomaly_data.get('warning_line_number')}):</b>\n"
            warning_content = anomaly_data.get('warning_line_content', 'N/A')
            if len(warning_content) > 150:
                warning_content = warning_content[:150] + "..."
            message += f"<code>{warning_content}</code>\n\n"

        # Классификация
        message += f"🔍 <b>Классификация:</b>\n"
        message += f"   • Anomaly ID: <code>{anomaly_data.get('anomaly_id', 'Unknown')}</code>\n"
        message += f"   • Problem ID: <code>{anomaly_data.get('problem_id', 'Unknown')}</code>\n"
        message += f"   • Уверенность: <b>{confidence:.2f}</b> {confidence_label}"

        # Если низкая уверенность - добавляем примечание
        if confidence < 0.3:
            message += f"\n\n<i>ℹ️ Анализ продолжается. Вы получите обновление если найдутся более подходящие WARNING.</i>"

        return message

    elif msg_type == "anomaly_update":
        anomaly_data = data.get("data", {})
        file_name = data.get("file_name", "Unknown")
        timestamp = data.get("timestamp", "")

        old_conf = anomaly_data.get('old_confidence', 0)
        new_conf = anomaly_data.get('new_confidence', 0)
        improvement = anomaly_data.get('improvement', 0)
        updates_count = anomaly_data.get('updates_count', 1)
        error_timestamp = anomaly_data.get('error_timestamp', '')[:19] if anomaly_data.get('error_timestamp') else 'N/A'

        # Заголовок
        message = f"🔄 <b>ОБНОВЛЕНИЕ АНАЛИЗА #{updates_count}</b>\n\n"
        message += f"Связано с ERROR от {error_timestamp}\n"
        message += f"📁 Файл: {file_name} (строка {anomaly_data.get('error_line_number', 'N/A')})\n"
        message += f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"

        # Улучшение
        message += f"✨ <b>НАЙДЕНО БОЛЕЕ ПОДХОДЯЩЕЕ СООТВЕТСТВИЕ!</b>\n\n"
        message += f"📈 <b>Уверенность:</b> {old_conf:.2f} → {new_conf:.2f} (+{improvement:.2f})\n\n"

        # Новый связанный WARNING
        if anomaly_data.get('warning_line_number'):
            warning_file = anomaly_data.get('warning_file_name', 'Unknown')
            message += f"⚠️ <b>Новый связанный WARNING из [{warning_file}] (строка {anomaly_data.get('warning_line_number')}):</b>\n"
            warning_content = anomaly_data.get('warning_line_content', 'N/A')
            if len(warning_content) > 150:
                warning_content = warning_content[:150] + "..."
            message += f"<code>{warning_content}</code>\n\n"

        # Обновлённая классификация
        message += f"🔍 <b>Обновлённая классификация:</b>\n"
        message += f"   • Anomaly ID: <code>{anomaly_data.get('anomaly_id', 'Unknown')}</code>\n"
        message += f"   • Problem ID: <code>{anomaly_data.get('problem_id', 'Unknown')}</code>\n"
        message += f"   • Уверенность: <b>{new_conf:.2f}</b> "

        # Уровень уверенности
        if new_conf < 0.3:
            message += "⚠️ НИЗКАЯ"
        elif new_conf < 0.6:
            message += "📊 СРЕДНЯЯ"
        else:
            message += "✅ ВЫСОКАЯ"

        return message

    elif msg_type == "monitoring_closed":
        anomaly_data = data.get("data", {})
        file_name = data.get("file_name", "Unknown")
        error_timestamp = anomaly_data.get('error_timestamp', '')[:19] if anomaly_data.get('error_timestamp') else 'N/A'
        final_conf = anomaly_data.get('final_confidence', 0)

        message = f"✅ <b>МОНИТОРИНГ ERROR ЗАВЕРШЁН</b>\n\n"
        message += f"📁 Файл: {file_name}\n"
        message += f"🕒 ERROR от: {error_timestamp}\n"
        message += f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        message += f"📊 Финальная уверенность: <b>{final_conf:.2f}</b>\n"
        message += f"🔍 Anomaly ID: <code>{anomaly_data.get('anomaly_id', 'Unknown')}</code>\n"
        message += f"🔍 Problem ID: <code>{anomaly_data.get('problem_id', 'Unknown')}</code>\n\n"
        message += f"<i>Мониторинг этого ERROR завершён (прошло 4 часа).</i>"

        return message

    elif msg_type == "status":
        status = data.get("status", "info")
        message = data.get("message", "")
        icon = "✅" if status == "success" else "❌" if status == "error" else "ℹ️"
        return f"{icon} <b>Статус:</b> {message}"

    else:
        return f"📨 Получено сообщение: {json.dumps(data, ensure_ascii=False)}"


async def broadcast_log_stream(bot: Bot):
    global log_stream_task

    server_url = get_server_url()
    reconnect_delay = 5  # секунд

    while True:
        try:
            async with websockets.connect(server_url) as websocket:
                print("🔌 Подключено к серверу логов (WebSocket)")
                while True:
                    message_data = await websocket.recv()

                    # Парсим JSON
                    try:
                        data = json.loads(message_data)
                        formatted_message = format_anomaly_message(data)
                    except json.JSONDecodeError:
                        # Если не JSON, отправляем как есть
                        formatted_message = f"📜 {message_data}"
                    except Exception as format_error:
                        formatted_message = f"⚠️ Ошибка форматирования: {format_error}\n\nДанные: {message_data}"

                    # Отправляем всем активным пользователям
                    for user_id in list(active_users):
                        try:
                            await bot.send_message(
                                user_id,
                                formatted_message,
                                parse_mode="HTML"
                            )
                        except Exception:
                            active_users.discard(user_id)

        except websockets.exceptions.ConnectionClosed:
            print(f"⚠️  WebSocket соединение закрыто. Переподключение через {reconnect_delay} сек...")
            await asyncio.sleep(reconnect_delay)
        except Exception as e:
            print(f"❌ Ошибка потока логов: {e}")
            print(f"🔄 Переподключение через {reconnect_delay} сек...")
            await asyncio.sleep(reconnect_delay)

        # Если нет активных пользователей - останавливаем
        if not active_users:
            log_stream_task = None
            print("🔴 Поток логов остановлен (нет активных пользователей)")
            break

@dp.startup()
async def on_startup_log_router(bot: Bot):
    global log_stream_task
    
    await restore_active_users("database.db")

    if active_users:
        print("🚀 Запуск потока логов (есть активные пользователи)")
        log_stream_task = asyncio.create_task(broadcast_log_stream(bot))

@dp.message(F.text == "📩Отправить лог-файлы")
async def send_log_file(message: Message, bot: Bot, state: FSMContext):
    await state.set_state(ClientState.sending_log_file)
    await bot.send_message(
        message.from_user.id,
        "📤 Шаг 1/2: Отправь мне лог-файлы в формате .log, .txt или .zip архив с логами.\n\n"
        "После этого я попрошу CSV файл с правилами классификации.",
        reply_markup=main_keyboard.cancel_keyboard(),
    )

@dp.message(ClientState.sending_log_file, F.text.casefold() == "❌отмена")
async def cancel_sending_log_file(message: Message, bot: Bot, state: FSMContext):
    await state.clear()
    await bot.send_message(
        message.from_user.id,
        "❌ Отправка лог-файла отменена. Если хочешь, можешь отправить файл позже.",
        reply_markup=main_keyboard.main_keyboard(),
    )

@dp.message(ClientState.sending_log_file, F.text, F.text.casefold() != "отмена")
async def invalid_input_during_sending_log_file(message: Message):
    await message.reply(
        "⚠️ Пожалуйста, отправь лог-файлы в формате .txt. Если хочешь отменить отправку, нажми 'Отмена'.",
        reply_markup=main_keyboard.cancel_keyboard(),
    )

@dp.message(ClientState.sending_log_file, F.document, ~F.media_group_id)
async def handle_single_log_file(message: Message, bot: Bot, state: FSMContext):
    doc: Document = message.document

    # Проверяем расширение (.txt, .log или .zip)
    allowed_extensions = ('.txt', '.log', '.zip')
    if not doc.file_name.endswith(allowed_extensions):
        await message.answer(
            f"⚠️ Файл {doc.file_name} не поддерживается.\n"
            f"Допустимые форматы: .txt, .log, .zip"
        )
        return

    # Отправляем сообщение о начале загрузки
    loading_msg = await message.answer(f"⏳ Загружаю файл {doc.file_name}...")

    os.makedirs("logs", exist_ok=True)

    # Скачиваем файл
    file_path = f"logs/{doc.file_name}"
    file = await bot.get_file(doc.file_id)
    await bot.download_file(file.file_path, file_path)

    # Сохраняем путь к лог-файлу в state
    await state.update_data(log_file_path=file_path)

    # Изменяем сообщение на успешную загрузку
    await bot.edit_message_text(
        chat_id=message.chat.id,
        message_id=loading_msg.message_id,
        text=f"✅ Лог-файл {doc.file_name} успешно загружен!\n\n"
             f"📤 Шаг 2/2: Теперь отправь CSV файл с правилами классификации."
    )

    # Переходим к следующему шагу - запрос CSV
    await state.set_state(ClientState.sending_csv_file)
    await message.answer(
        "Жду CSV файл...",
        reply_markup=main_keyboard.cancel_keyboard()
    )

@dp.message(ClientState.sending_log_file, F.document, F.media_group_id)
async def handle_media_group_logs(message: Message, album: List[Message], bot: Bot, state: FSMContext):
    # Отправляем сообщение о начале загрузки
    loading_msg = await message.answer(f"⏳ Загружаю {len(album)} файл(ов)...")

    os.makedirs("logs", exist_ok=True)

    files_list = []
    allowed_extensions = ('.txt', '.log')

    # Скачиваем все файлы из альбома
    for msg in album:
        doc: Document = msg.document
        if not doc.file_name.endswith(allowed_extensions):
            await msg.answer(f"⚠️ Файл {doc.file_name} пропущен (неподдерживаемый формат).")
            continue

        file_path = f"logs/{doc.file_name}"
        file = await bot.get_file(doc.file_id)
        await bot.download_file(file.file_path, file_path)

        files_list.append((file_path, doc.file_name))

    if not files_list:
        await bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=loading_msg.message_id,
            text="❌ Нет подходящих файлов для анализа."
        )
        await state.clear()
        return

    # Создаем ZIP архив из всех файлов
    zip_name = album[0].media_group_id or "logs_group"
    zip_path = f"logs/{zip_name}.zip"

    with zipfile.ZipFile(zip_path, "w") as zipf:
        for path, name in files_list:
            zipf.write(path, arcname=name)

    # Удаляем отдельные файлы (оставляем только ZIP)
    for path, _ in files_list:
        if os.path.exists(path):
            os.remove(path)

    # Сохраняем путь к ZIP архиву в state
    await state.update_data(log_file_path=zip_path)

    # Изменяем сообщение на успешную загрузку
    await bot.edit_message_text(
        chat_id=message.chat.id,
        message_id=loading_msg.message_id,
        text=f"✅ Успешно загружено {len(files_list)} лог-файл(ов)!\n\n"
             f"📤 Шаг 2/2: Теперь отправь CSV файл с правилами классификации."
    )

    # Переходим к следующему шагу - запрос CSV
    await state.set_state(ClientState.sending_csv_file)
    await message.answer(
        "Жду CSV файл...",
        reply_markup=main_keyboard.cancel_keyboard()
    )

# Обработчики для состояния отправки CSV файла
@dp.message(ClientState.sending_csv_file, F.text.casefold() == "❌отмена")
async def cancel_sending_csv_file(message: Message, bot: Bot, state: FSMContext):
    # Очищаем сохраненные файлы
    data = await state.get_data()
    log_file_path = data.get('log_file_path')
    if log_file_path and os.path.exists(log_file_path):
        os.remove(log_file_path)

    await state.clear()
    await bot.send_message(
        message.from_user.id,
        "❌ Отправка файлов отменена.",
        reply_markup=main_keyboard.main_keyboard(),
    )


@dp.message(ClientState.sending_csv_file, F.text)
async def invalid_input_during_sending_csv_file(message: Message):
    await message.reply(
        "⚠️ Пожалуйста, отправь CSV файл с правилами. Если хочешь отменить отправку, нажми 'Отмена'.",
        reply_markup=main_keyboard.cancel_keyboard(),
    )


@dp.message(ClientState.sending_csv_file, F.document)
async def handle_csv_file(message: Message, bot: Bot, state: FSMContext):
    doc: Document = message.document

    # Проверяем расширение (.csv)
    if not doc.file_name.endswith('.csv'):
        await message.answer(
            f"⚠️ Файл {doc.file_name} не является CSV файлом.\n"
            f"Пожалуйста, отправь файл с расширением .csv"
        )
        return

    # Отправляем сообщение о начале загрузки CSV
    loading_msg = await message.answer(f"⏳ Загружаю файл {doc.file_name}...")

    os.makedirs("logs", exist_ok=True)

    # Скачиваем CSV файл
    csv_path = f"logs/{doc.file_name}"
    file = await bot.get_file(doc.file_id)
    await bot.download_file(file.file_path, csv_path)

    # Получаем путь к лог-файлу из state
    data = await state.get_data()
    log_file_path = data.get('log_file_path')

    if not log_file_path or not os.path.exists(log_file_path):
        await bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=loading_msg.message_id,
            text="❌ Ошибка: лог-файл не найден. Попробуй начать сначала."
        )
        await state.clear()
        return

    # Изменяем сообщение на успешную загрузку
    await bot.edit_message_text(
        chat_id=message.chat.id,
        message_id=loading_msg.message_id,
        text=f"✅ CSV файл {doc.file_name} успешно загружен!\n\n⏳ Анализирую файлы..."
    )

    try:
        # Отправляем на анализ через API с форматом XLSX
        result = await api_client.analyze_logs(
            user_id=message.from_user.id,
            log_file_path=log_file_path,
            csv_file_path=csv_path,
            output_format="xlsx"
        )

        # Получаем XLSX файл
        xlsx_content = result.get("xlsx_content")

        if xlsx_content:
            # Создаем временный файл для отправки
            xlsx_filename = "detected_anomalies.xlsx"
            xlsx_temp_path = f"logs/{xlsx_filename}"

            with open(xlsx_temp_path, "wb") as f:
                f.write(xlsx_content)

            # Отправляем XLSX файл пользователю
            from aiogram.types import FSInputFile
            xlsx_file = FSInputFile(xlsx_temp_path, filename=xlsx_filename)
            await message.answer_document(
                xlsx_file,
                caption="📊 Результаты анализа логов в формате XLSX"
            )

            # Удаляем временный XLSX файл
            if os.path.exists(xlsx_temp_path):
                os.remove(xlsx_temp_path)
        else:
            await message.answer("❌ Не удалось получить XLSX файл")

    except httpx.HTTPStatusError as e:
        error_detail = e.response.json().get('detail', str(e)) if e.response.headers.get('content-type') == 'application/json' else str(e)
        await message.answer(
            f"❌ Ошибка API ({e.response.status_code}):\n{error_detail}"
        )
    except Exception as e:
        await message.answer(f"❌ Ошибка анализа: {str(e)}")
    finally:
        # Очистка всех файлов
        if os.path.exists(log_file_path):
            os.remove(log_file_path)
        if os.path.exists(csv_path):
            os.remove(csv_path)

        await state.clear()
        await message.answer(
            "✅ Анализ завершен!",
            reply_markup=main_keyboard.main_keyboard()
        )


@dp.message(F.text == "🤖Подключиться к потоку анномалий")
async def connect_to_log_stream(message: Message, bot: Bot, state: FSMContext):
    global log_stream_task

    user_id = message.from_user.id
    active_users.add(user_id)
    await state.set_state(ClientState.connecting_to_log_stream)

    # Запускаем WebSocket stream если еще не запущен
    if not log_stream_task or log_stream_task.done():
        print(f"🚀 Запуск потока логов (пользователь {user_id})")
        log_stream_task = asyncio.create_task(broadcast_log_stream(bot))

    await bot.send_message(
        message.from_user.id,
        (
            "🔗 Ты подключен к потоку аномалий логов с сервера\.\n"
            "❗️ *Важно\!* Не забудь отключиться от потока, когда закончишь работу с логами\."
        ),
        parse_mode="MarkdownV2",
        reply_markup=main_keyboard.disconnect_keyboard(),
    )

@dp.message(Command(commands=["connect_logs"]))
async def connect_logs_command(message: Message, bot: Bot, state: FSMContext):
    global log_stream_task

    user_id = message.from_user.id
    active_users.add(user_id)
    await state.set_state(ClientState.connecting_to_log_stream)

    # Запускаем WebSocket stream если еще не запущен
    if not log_stream_task or log_stream_task.done():
        print(f"🚀 Запуск потока логов (пользователь {user_id})")
        log_stream_task = asyncio.create_task(broadcast_log_stream(bot))

    await bot.send_message(
        message.from_user.id,
        (
            "🔗 Ты подключен к потоку аномалий логов с сервера\.\n"
            "❗️ *Важно\!* Не забудь отключиться от потока, когда закончишь работу с логами\."
        ),
        parse_mode="MarkdownV2",
        reply_markup=main_keyboard.disconnect_keyboard(),
    )

@dp.message(ClientState.connecting_to_log_stream, F.text.casefold() == "❌отключиться")
async def disconnect_from_log_stream(message: Message, bot: Bot, state: FSMContext):
    user_id = message.from_user.id

    if user_id in active_users:
        active_users.discard(user_id)

    await state.clear()

    await bot.send_message(
        user_id,
        "❌ Вы отключены от потока логов.",
        reply_markup=main_keyboard.main_keyboard()
    )

    global log_stream_task
    if not active_users and log_stream_task:
        log_stream_task.cancel()
        log_stream_task = None
        print("🔴 Поток логов остановлен — нет активных пользователей")