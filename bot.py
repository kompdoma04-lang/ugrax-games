
import os
import asyncio
import uuid

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery
)
from aiogram.webhook.aiohttp_server import (
    SimpleRequestHandler,
    setup_application
)


# =====================================
# НАСТРОЙКИ
# =====================================

TOKEN = os.getenv("BOT_TOKEN")

BASE_URL = (
    os.getenv("WEBHOOK_BASE_URL")
    or os.getenv("RENDER_EXTERNAL_URL")
)

SECRET = os.getenv("WEBHOOK_SECRET")

PATH = "/telegram-webhook"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not BASE_URL:
    raise RuntimeError("WEBHOOK_BASE_URL or RENDER_EXTERNAL_URL is missing")

if not SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing")


# =====================================
# СОЗДАНИЕ БОТА
# =====================================

bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}


# =====================================
# КЛАВИАТУРА КАМЕНЬ, НОЖНИЦЫ, БУМАГА
# =====================================

def rps_keyboard(gid):

    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="✊ Камень",
                callback_data=f"r:{gid}:rock"
            ),
            InlineKeyboardButton(
                text="✋ Бумага",
                callback_data=f"r:{gid}:paper"
            ),
            InlineKeyboardButton(
                text="✌️ Ножницы",
                callback_data=f"r:{gid}:scissors"
            )
        ]]
    )


# =====================================
# КЛАВИАТУРА КРЕСТИКИ-НОЛИКИ
# =====================================

def ttt_keyboard(gid, board):

    buttons = [
        InlineKeyboardButton(
            text=board[i] or "▫️",
            callback_data=f"t:{gid}:{i}"
        )
        for i in range(9)
    ]

    return InlineKeyboardMarkup(
        inline_keyboard=[
            buttons[:3],
            buttons[3:6],
            buttons[6:9]
        ]
    )


# =====================================
# INLINE МЕНЮ
# =====================================

@dp.inline_query()
async def inline_games(query: InlineQuery):

    results = []

    # Камень, ножницы, бумага

    gid = uuid.uuid4().hex[:8]

    games[gid] = {
        "type": "rps",
        "moves": {}
    }

    results.append(
        InlineQueryResultArticle(
            id=gid,
            title="✊ Камень, ножницы, бумага",
            description="Играй с другом",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "✊ КАМЕНЬ, НОЖНИЦЫ, БУМАГА\n\n"
                    "Оба игрока выбирают ход!\n"
                    "Выборы раскроются одновременно."
                )
            ),
            reply_markup=rps_keyboard(gid)
        )
    )

    # Крестики-нолики

    gid = uuid.uuid4().hex[:8]

    games[gid] = {
        "type": "ttt",
        "board": [""] * 9,
        "players": {},
        "turn": "X"
    }

    results.append(
        InlineQueryResultArticle(
            id=gid,
            title="❌ Крестики-нолики",
            description="Играй с другом",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "❌ КРЕСТИКИ-НОЛИКИ\n\n"
                    "Первый ход — ❌.\n"
                    "Нажмите на клетку, чтобы сделать ход."
                )
            ),
            reply_markup=ttt_keyboard(gid, [""] * 9)
        )
    )

    await query.answer(
        results,
        cache_time=0,
        is_personal=True
    )


# =====================================
# РЕЗУЛЬТАТ КАМЕНЬ, НОЖНИЦЫ, БУМАГА
# =====================================

def rps_winner(a, b):

    if a == b:
        return "🤝 Ничья!"

    wins = {
        "rock": "scissors",
        "scissors": "paper",
        "paper": "rock"
    }

    if wins[a] == b:
        return "🏆 Победил первый игрок!"

    return "🏆 Победил второй игрок!"


# =====================================
# ИГРА КАМЕНЬ, НОЖНИЦЫ, БУМАГА
# =====================================

@dp.callback_query(F.data.startswith("r:"))
async def rps_game(call: CallbackQuery):

    _, gid, move = call.data.split(":")

    game = games.get(gid)

    if not game or game["type"] != "rps":
        await call.answer(
            "Игра завершена.",
            show_alert=True
        )
        return

    moves = game["moves"]
    user = call.from_user.id

    if move not in ("rock", "paper", "scissors"):
        await call.answer("Неверный ход.")
        return

    if user in moves:
        await call.answer("Ты уже сделал ход!")
        return

    if len(moves) >= 2:
        await call.answer("Игра завершена.")
        return

    moves[user] = move

    await call.answer("Ход принят! Он скрыт.")

    # Ожидание второго игрока

    if len(moves) == 1:

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "✊ ИГРА ИДЁТ\n\n"
                "⏳ Ожидаем второго игрока..."
            ),
            reply_markup=rps_keyboard(gid)
        )

        return

    # Оба игрока сделали ход

    values = list(moves.values())

    names = {
        "rock": "✊ Камень",
        "paper": "✋ Бумага",
        "scissors": "✌️ Ножницы"
    }

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=(
            "🏁 ИГРА ЗАВЕРШЕНА!\n\n"
            f"Первый игрок: {names[values[0]]}\n"
            f"Второй игрок: {names[values[1]]}\n\n"
            f"{rps_winner(values[0], values[1])}"
        ),
        reply_markup=None
    )

    games.pop(gid, None)


# =====================================
# ПРОВЕРКА ПОБЕДЫ В КРЕСТИКАХ-НОЛИКАХ
# =====================================

def check_winner(board):

    lines = [
        (0, 1, 2),
        (3, 4, 5),
        (6, 7, 8),
        (0, 3, 6),
        (1, 4, 7),
        (2, 5, 8),
        (0, 4, 8),
        (2, 4, 6)
    ]

    for a, b, c in lines:

        if board[a] == board[b] == board[c] != "":
            return board[a]

    return None


# =====================================
# ИГРА КРЕСТИКИ-НОЛИКИ
# =====================================

@dp.callback_query(F.data.startswith("t:"))
async def ttt_game(call: CallbackQuery):

    _, gid, cell = call.data.split(":")
    cell = int(cell)

    game = games.get(gid)

    if not game or game["type"] != "ttt":
        await call.answer("Игра завершена.")
        return

    if cell < 0 or cell > 8:
        await call.answer("Неверная клетка.")
        return

    board = game["board"]
    players = game["players"]
    user = call.from_user.id

    # Определяем игрока

    if user not in players:

        if len(players) >= 2:
            await call.answer(
                "Уже играют два человека.",
                show_alert=True
            )
            return

        players[user] = (
            "X" if len(players) == 0 else "O"
        )

    symbol = players[user]

    # Проверяем очередь

    if symbol != game["turn"]:
        await call.answer("Сейчас ход другого игрока.")
        return

    # Проверяем клетку

    if board[cell]:
        await call.answer("Клетка занята.")
        return

    board[cell] = symbol

    # Проверяем победу

    winner = check_winner(board)

    if winner:

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "🏆 ИГРА ЗАВЕРШЕНА!\n\n"
                f"Победили {'❌' if winner == 'X' else '⭕'}!"
            ),
            reply_markup=None
        )

        games.pop(gid, None)

        await call.answer("Победа!")
        return

    # Проверяем ничью

    if all(board):

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text="🤝 Игра закончилась ничьей!",
            reply_markup=None
        )

        games.pop(gid, None)

        await call.answer()
        return

    # Передаём ход

    game["turn"] = (
        "O" if symbol == "X" else "X"
    )

    next_symbol = (
        "❌" if game["turn"] == "X" else "⭕"
    )

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=(
            "❌ КРЕСТИКИ-НОЛИКИ\n\n"
            f"Ход: {next_symbol}"
        ),
        reply_markup=ttt_keyboard(gid, board)
    )

    await call.answer("Ход сделан!")


# =====================================
# ПРОВЕРКА РАБОТЫ СЕРВЕРА
# =====================================

async def health(request):

    return web.Response(
        text="UGRA X Games is running!"
    )


# =====================================
# WEBHOOK
# =====================================

async def on_startup(app):

    webhook_url = BASE_URL.rstrip("/") + PATH

    await bot.set_webhook(
        url=webhook_url,
        secret_token=SECRET,
        allowed_updates=dp.resolve_used_update_types()
    )

    print("Webhook установлен:", webhook_url)


async def on_shutdown(app):

    await bot.delete_webhook()
    await bot.session.close()


# =====================================
# ЗАПУСК СЕРВЕРА
# =====================================

async def main():

    app = web.Application()

    app.router.add_get("/", health)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=SECRET
    ).register(
        app,
        path=PATH
    )

    setup_application(
        app,
        dp,
        bot=bot
    )

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    port = int(os.getenv("PORT", "10000"))

    runner = web.AppRunner(app)

    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        port
    )

    await site.start()

    print("UGRA X Games запущен!")

    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
