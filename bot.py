
import os
import asyncio
import uuid
import random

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
BASE_URL = os.getenv("WEBHOOK_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL")
SECRET = os.getenv("WEBHOOK_SECRET")

PATH = "/telegram-webhook"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not BASE_URL:
    raise RuntimeError("WEBHOOK_BASE_URL is missing")

if not SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing")


# =====================================
# БОТ
# =====================================

bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}


# =====================================
# ЖИВОТНЫЕ
# =====================================

ANIMALS = [
    ("🐶", "Собака"),
    ("🐱", "Кошка"),
    ("🦁", "Лев"),
    ("🐯", "Тигр"),
    ("🐘", "Слон"),
    ("🦒", "Жираф"),
    ("🐼", "Панда"),
    ("🐻", "Медведь"),
    ("🦊", "Лиса"),
    ("🐺", "Волк"),
    ("🐵", "Обезьяна"),
    ("🐸", "Лягушка"),
    ("🐧", "Пингвин"),
    ("🐬", "Дельфин"),
    ("🦈", "Акула"),
    ("🐢", "Черепаха"),
    ("🐰", "Кролик"),
    ("🐴", "Лошадь"),
    ("🐮", "Корова"),
    ("🐊", "Крокодил")
]


# =====================================
# КЛАВИАТУРЫ
# =====================================

def rps_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✊ Камень", callback_data=f"r:{gid}:rock"),
            InlineKeyboardButton(text="✋ Бумага", callback_data=f"r:{gid}:paper"),
            InlineKeyboardButton(text="✌️ Ножницы", callback_data=f"r:{gid}:scissors")
        ]]
    )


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


def animal_keyboard(gid):
    buttons = []

    for i, (emoji, name) in enumerate(ANIMALS):
        buttons.append(
            InlineKeyboardButton(
                text=f"{emoji} {name}",
                callback_data=f"a:{gid}:{i}"
            )
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            buttons[i:i + 4]
            for i in range(0, 20, 4)
        ]
    )


def dice_join_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="⚔️ Принять батл",
                callback_data=f"d:{gid}:join"
            )
        ]]
    )


def dice_roll_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🎲 Бросить кубик",
                callback_data=f"d:{gid}:roll"
            )
        ]]
    )


# =====================================
# INLINE МЕНЮ
# =====================================

@dp.inline_query()
async def inline_games(query: InlineQuery):

    results = []
    search = query.query.lower().strip()

    # УГАДАЙ ЖИВОТНОЕ

    if "живот" in search or "угадай" in search:

        for i, (emoji, name) in enumerate(ANIMALS):
            gid = uuid.uuid4().hex[:8]

            games[gid] = {
                "type": "animal",
                "animal": i,
                "owner": query.from_user.id,
                "guesser": None,
                "attempts": 0
            }

            results.append(
                InlineQueryResultArticle(
                    id=gid,
                    title=f"{emoji} Загадать: {name}",
                    description="Загадай животное другу",
                    input_message_content=InputTextMessageContent(
                        message_text=(
                            "🐾 УГАДАЙ ЖИВОТНОЕ!\n\n"
                            "Один игрок загадал животное.\n"
                            "Другому нужно угадать его!\n\n"
                            "🎯 У тебя есть 5 попыток."
                        )
                    ),
                    reply_markup=animal_keyboard(gid)
                )
            )

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # КУБИК

    if "куб" in search or "dice" in search:

        gid = uuid.uuid4().hex[:8]

        games[gid] = {
            "type": "dice",
            "owner": query.from_user.id,
            "opponent": None,
            "rolls": {}
        }

        results.append(
            InlineQueryResultArticle(
                id=gid,
                title="🎲 Дуэль на кубиках",
                description="Бросьте кубики и узнайте победителя",
                input_message_content=InputTextMessageContent(
                    message_text=(
                        "🎲 ДУЭЛЬ НА КУБИКАХ\n\n"
                        "Создатель игры ждёт соперника!\n"
                        "Нажми кнопку, чтобы принять вызов."
                    )
                ),
                reply_markup=dice_join_keyboard(gid)
            )
        )

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # КАМЕНЬ, НОЖНИЦЫ, БУМАГА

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

    # КРЕСТИКИ-НОЛИКИ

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

    await query.answer(results, cache_time=0, is_personal=True)


# =====================================
# КАМЕНЬ, НОЖНИЦЫ, БУМАГА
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


@dp.callback_query(F.data.startswith("r:"))
async def rps_game(call: CallbackQuery):

    _, gid, move = call.data.split(":")
    game = games.get(gid)

    if not game or game["type"] != "rps":
        await call.answer("Игра завершена.", show_alert=True)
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

    if len(moves) == 1:
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text="✊ ИГРА ИДЁТ\n\n⏳ Ожидаем второго игрока...",
            reply_markup=rps_keyboard(gid)
        )
        return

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
# КРЕСТИКИ-НОЛИКИ
# =====================================

def check_winner(board):

    lines = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]

    for a, b, c in lines:
        if board[a] == board[b] == board[c] != "":
            return board[a]

    return None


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

    if user not in players:
        if len(players) >= 2:
            await call.answer("Уже играют два человека.", show_alert=True)
            return

        players[user] = "X" if len(players) == 0 else "O"

    symbol = players[user]

    if symbol != game["turn"]:
        await call.answer("Сейчас ход другого игрока.")
        return

    if board[cell]:
        await call.answer("Клетка занята.")
        return

    board[cell] = symbol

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

    if all(board):
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text="🤝 Игра закончилась ничьей!",
            reply_markup=None
        )
        games.pop(gid, None)
        await call.answer()
        return

    game["turn"] = "O" if symbol == "X" else "X"
    next_symbol = "❌" if game["turn"] == "X" else "⭕"

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=f"❌ КРЕСТИКИ-НОЛИКИ\n\nХод: {next_symbol}",
        reply_markup=ttt_keyboard(gid, board)
    )

    await call.answer("Ход сделан!")


# =====================================
# УГАДАЙ ЖИВОТНОЕ
# =====================================

@dp.callback_query(F.data.startswith("a:"))
async def animal_game(call: CallbackQuery):

    _, gid, animal_index = call.data.split(":")
    animal_index = int(animal_index)

    game = games.get(gid)

    if not game or game["type"] != "animal":
        await call.answer("Игра завершена.")
        return

    if animal_index < 0 or animal_index >= len(ANIMALS):
        await call.answer("Неверный вариант.")
        return

    user = call.from_user.id

    if user == game["owner"]:
        await call.answer("Ты загадал животное! Пусть угадывает друг.", show_alert=True)
        return

    if game["guesser"] is None:
        game["guesser"] = user

    if game["guesser"] != user:
        await call.answer("Эту игру уже угадывает другой игрок.", show_alert=True)
        return

    correct_index = game["animal"]
    game["attempts"] += 1

    if animal_index == correct_index:

        emoji, name = ANIMALS[correct_index]

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "🏆 ПРАВИЛЬНО!\n\n"
                f"Загаданное животное: {emoji} {name}\n\n"
                f"🎯 Использовано попыток: {game['attempts']}\n"
                "🎉 Ты победил!"
            ),
            reply_markup=None
        )

        games.pop(gid, None)
        await call.answer("Ты угадал!")
        return

    remaining = 5 - game["attempts"]

    if remaining <= 0:

        emoji, name = ANIMALS[correct_index]

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "😢 ПОПЫТКИ ЗАКОНЧИЛИСЬ!\n\n"
                f"Загадано было: {emoji} {name}\n\n"
                "В этот раз не получилось!"
            ),
            reply_markup=None
        )

        games.pop(gid, None)
        await call.answer("Попытки закончились!")
        return

    emoji, name = ANIMALS[animal_index]

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=(
            "🐾 УГАДАЙ ЖИВОТНОЕ!\n\n"
            f"❌ {emoji} {name} — неправильный ответ!\n\n"
            f"🎯 Осталось попыток: {remaining}"
        ),
        reply_markup=animal_keyboard(gid)
    )

    await call.answer("Не угадал! Попробуй ещё.")


# =====================================
# КУБИК — ПРИНЯТИЕ БАТЛА
# =====================================

@dp.callback_query(F.data.startswith("d:"))
async def dice_game(call: CallbackQuery):

    _, gid, action = call.data.split(":")
    game = games.get(gid)

    if not game or game["type"] != "dice":
        await call.answer("Игра завершена.", show_alert=True)
        return

    user = call.from_user.id

    # Принять батл

    if action == "join":

        if user == game["owner"]:
            await call.answer("Ты не можешь принять собственный батл.")
            return

        if game["opponent"] is not None:
            await call.answer("Батл уже принят!", show_alert=True)
            return

        game["opponent"] = user

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "🎲 ДУЭЛЬ НА КУБИКАХ\n\n"
                "⚔️ Два игрока готовы!\n\n"
                "Каждый должен бросить кубик.\n"
                "У кого число больше — тот победил!"
            ),
            reply_markup=dice_roll_keyboard(gid)
        )

        await call.answer("Ты принял батл!")
        return

    # Бросок кубика

    if action == "roll":

        if user not in (game["owner"], game["opponent"]):
            await call.answer("Ты не участвуешь в этом батле!", show_alert=True)
            return

        if game["opponent"] is None:
            await call.answer("Сначала дождись соперника!")
            return

        if user in game["rolls"]:
            await call.answer("Ты уже бросил кубик!")
            return

        game["rolls"][user] = random.randint(1, 6)

        await call.answer("🎲 Кубик брошен!")

        if len(game["rolls"]) == 1:

            await bot.edit_message_text(
                inline_message_id=call.inline_message_id,
                text=(
                    "🎲 ДУЭЛЬ ИДЁТ!\n\n"
                    "✅ Один игрок уже бросил кубик.\n"
                    "⏳ Ждём второго игрока..."
                ),
                reply_markup=dice_roll_keyboard(gid)
            )

            return

        first = game["rolls"][game["owner"]]
        second = game["rolls"][game["opponent"]]

        if first > second:
            result = "🏆 Победил первый игрок!"
        elif second > first:
            result = "🏆 Победил второй игрок!"
        else:
            result = "🤝 Ничья!"

        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=(
                "🎲 РЕЗУЛЬТАТ ДУЭЛИ\n\n"
                f"Первый игрок: 🎲 {first}\n"
                f"Второй игрок: 🎲 {second}\n\n"
                f"{result}"
            ),
            reply_markup=None
        )

        games.pop(gid, None)
        return


# =====================================
# ПРОВЕРКА СЕРВЕРА
# =====================================

async def health(request):
    return web.Response(text="UGRA X Games is running!")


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
# ЗАПУСК
# =====================================

async def main():

    app = web.Application()

    app.router.add_get("/", health)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=SECRET
    ).register(app, path=PATH)

    setup_application(app, dp, bot=bot)

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    port = int(os.getenv("PORT", "10000"))

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    print("UGRA X Games запущен!")

    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())

