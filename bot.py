
import os
import asyncio
import uuid
import random
import time

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    Message
)
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramBadRequest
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
GAME_TTL = 3 * 60 * 60

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not BASE_URL:
    raise RuntimeError("WEBHOOK_BASE_URL is missing")

if not SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing")


# =====================================
# БОТ И ДАННЫЕ
# =====================================

bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}
game_lock = asyncio.Lock()


# =====================================
# ОБЩИЕ ФУНКЦИИ
# =====================================

def new_id():
    return uuid.uuid4().hex[:8]


def player_name(user):
    if user.username:
        return f"@{user.username}"
    return user.full_name or "Игрок"


def draw_text():
    return "\n\n🤝 Ничья!"


def cleanup_games():
    now = time.time()

    expired = [
        gid for gid, game in games.items()
        if now - game.get("created", now) > GAME_TTL
    ]

    for gid in expired:
        games.pop(gid, None)


async def safe_edit(call, text, keyboard=None):
    if not call.inline_message_id:
        return

    try:
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=text,
            reply_markup=keyboard
        )
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            print("Ошибка изменения сообщения:", error)


# =====================================
# 24 ЖИВОТНЫХ
# =====================================

ANIMALS = [
    ("🐶", "Собака"),
    ("🐱", "Кошка"),
    ("🐹", "Хомяк"),
    ("🐰", "Кролик"),
    ("🦊", "Лиса"),
    ("🐺", "Волк"),
    ("🦁", "Лев"),
    ("🐯", "Тигр"),
    ("🐻", "Медведь"),
    ("🐼", "Панда"),
    ("🐘", "Слон"),
    ("🦒", "Жираф"),
    ("🐴", "Лошадь"),
    ("🐮", "Корова"),
    ("🐷", "Свинья"),
    ("🐧", "Пингвин"),
    ("🦉", "Сова"),
    ("🦅", "Орёл"),
    ("🦜", "Попугай"),
    ("🐬", "Дельфин"),
    ("🦈", "Акула"),
    ("🐊", "Крокодил"),
    ("🐢", "Черепаха"),
    ("🐸", "Лягушка")
]


# =====================================
# КЛАВИАТУРЫ
# =====================================

def rps_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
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
    ]])


def ttt_keyboard(gid, board):
    buttons = [
        InlineKeyboardButton(
            text=board[i] or "▫️",
            callback_data=f"t:{gid}:{i}"
        )
        for i in range(9)
    ]

    return InlineKeyboardMarkup(inline_keyboard=[
        buttons[:3],
        buttons[3:6],
        buttons[6:9]
    ])


def dice_join_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚔️ Принять батл",
            callback_data=f"d:{gid}:join"
        )
    ]])


def dice_roll_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🎲 Бросить кубик",
            callback_data=f"d:{gid}:roll"
        )
    ]])


def coin_join_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚔️ Принять вызов",
            callback_data=f"c:{gid}:join"
        )
    ]])


def coin_choose_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🪙 Орёл",
            callback_data=f"c:{gid}:heads"
        ),
        InlineKeyboardButton(
            text="⚫ Решка",
            callback_data=f"c:{gid}:tails"
        )
    ]])


def animal_join_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚔️ Принять вызов",
            callback_data=f"a:{gid}:join"
        )
    ]])


def box_open_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🔓 Открыть коробку",
            callback_data=f"b:{gid}"
        )
    ]])


# =====================================
# ВЫБОР ЖИВОТНОГО — 4 В РЯД
# =====================================

def animal_pick_keyboard(gid):
    buttons = []

    for index, (emoji, name) in enumerate(ANIMALS):
        buttons.append(
            InlineKeyboardButton(
                text=f"{emoji} {name}",
                callback_data=f"a:{gid}:pick:{index}"
            )
        )

    rows = [
        buttons[i:i + 4]
        for i in range(0, len(buttons), 4)
    ]

    return InlineKeyboardMarkup(inline_keyboard=rows)


# =====================================
# ИГРОВОЙ СПИСОК — 4 В РЯД
# =====================================

def animal_play_keyboard(gid, game):
    rows = [[
        InlineKeyboardButton(
            text="✅ Да",
            callback_data=f"a:{gid}:yes"
        ),
        InlineKeyboardButton(
            text="❌ Нет",
            callback_data=f"a:{gid}:no"
        )
    ]]

    buttons = []

    for index, (emoji, name) in enumerate(ANIMALS):
        if index in game["remaining"]:
            label = f"{emoji} {name}"
        else:
            label = f"✖️ {name}"

        buttons.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"a:{gid}:remove:{index}"
            )
        )

    rows.extend([
        buttons[i:i + 4]
        for i in range(0, len(buttons), 4)
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# =====================================
# СОЗДАНИЕ ИГРЫ С ЖИВОТНЫМИ
# =====================================

def create_animal_game(user):
    gid = new_id()

    games[gid] = {
        "type": "animal",
        "owner": user.id,
        "owner_name": player_name(user),
        "guesser": None,
        "guesser_name": None,
        "animal": None,
        "selected": False,
        "remaining": set(range(len(ANIMALS))),
        "last_answer": None,
        "questions": 0,
        "created": time.time()
    }

    return gid


def animal_status(game):
    return (
        "🐾 УГАДАЙ ЖИВОТНОЕ\n\n"
        f"🧠 Загадывает: {game['owner_name']}\n"
        f"🔎 Угадывает: {game['guesser_name']}\n\n"
        f"❓ Вопросов: {game['questions']}\n"
        f"🐾 Осталось вариантов: {len(game['remaining'])}\n"
        f"💬 Последний ответ: {game['last_answer'] or 'Пока нет'}\n\n"
        "Задавайте вопросы друг другу в чате.\n"
        "Загадавший отвечает кнопками «Да» или «Нет».\n"
        "Угадывающий убирает неподходящих животных."
    )


# =====================================
# INLINE-МЕНЮ
# =====================================

@dp.inline_query()
async def inline_games(query: InlineQuery):
    cleanup_games()

    search = query.query.strip().lower()
    results = []

    # =================================
    # ПЕРСОНАЛЬНАЯ ИЛИ ОБЩАЯ КОРОБКА
    # =================================

    if search.startswith("бокс ") or search.startswith("коробка "):

        parts = query.query.strip().split(maxsplit=2)

        command = parts[0].lower()

        if command == "бокс":
            # Формат:
            # бокс @username секрет

            if len(parts) < 3:
                await query.answer([], cache_time=0)
                return

            target = parts[1].strip()
            secret_text = parts[2].strip()

            if not target.startswith("@"):
                await query.answer([], cache_time=0)
                return

            target_username = target[1:].lower()

            if not target_username:
                await query.answer([], cache_time=0)
                return

            private_box = True

        else:
            # Формат:
            # коробка секрет

            if len(parts) < 2:
                await query.answer([], cache_time=0)
                return

            secret_text = " ".join(parts[1:]).strip()
            target_username = None
            private_box = False

        if not secret_text:
            await query.answer([], cache_time=0)
            return

        # Всплывающее окно Telegram ограничено по длине.
        # Оставляем запас для заголовка.
        if len(secret_text) > 160:
            await query.answer([], cache_time=0)
            return

        gid = new_id()

        games[gid] = {
            "type": "box",
            "secret": secret_text,
            "owner": query.from_user.id,
            "target_username": target_username,
            "private": private_box,
            "opened": False,
            "created": time.time()
        }

        if private_box:
            description = f"Только для @{target_username}"
        else:
            description = "Открыть может любой участник чата"

        results.append(InlineQueryResultArticle(
            id=gid,
            title="📦 Секретная коробка",
            description=description,
            input_message_content=InputTextMessageContent(
                message_text=(
                    "📦 СЕКРЕТНАЯ КОРОБКА\n\n"
                    + (
                        f"🔒 Только для @{target_username}\n\n"
                        if private_box else
                        "🌍 Открытая коробка\n\n"
                    )
                    + "🎁 Внутри спрятан секрет!"
                )
            ),
            reply_markup=box_open_keyboard(gid)
        ))

        await query.answer(
            results,
            cache_time=0,
            is_personal=True
        )
        return

    # =================================
    # КУБИКИ
    # =================================

    if search in ("кубик", "кубики", "dice"):
        gid = new_id()

        games[gid] = {
            "type": "dice",
            "owner": query.from_user.id,
            "owner_name": player_name(query.from_user),
            "opponent": None,
            "opponent_name": None,
            "rolls": {},
            "created": time.time()
        }

        results.append(InlineQueryResultArticle(
            id=gid,
            title="🎲 Дуэль на кубиках",
            description="Бросьте кубики и узнайте победителя",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "🎲 ДУЭЛЬ НА КУБИКАХ\n\n"
                    f"👤 Создатель: {player_name(query.from_user)}\n"
                    "⚔️ Создатель ждёт соперника!"
                )
            ),
            reply_markup=dice_join_keyboard(gid)
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # =================================
    # ОРЁЛ ИЛИ РЕШКА
    # =================================

    if search in ("орел", "орёл", "решка", "монетка"):
        gid = new_id()

        games[gid] = {
            "type": "coin",
            "owner": query.from_user.id,
            "owner_name": player_name(query.from_user),
            "opponent": None,
            "opponent_name": None,
            "choice": None,
            "finished": False,
            "created": time.time()
        }

        results.append(InlineQueryResultArticle(
            id=gid,
            title="🪙 Орёл или решка",
            description="Вызови друга на дуэль с монеткой",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "🪙 ОРЁЛ ИЛИ РЕШКА\n\n"
                    f"👤 Игрок: {player_name(query.from_user)}\n"
                    "⚔️ Ожидаем соперника!"
                )
            ),
            reply_markup=coin_join_keyboard(gid)
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # =================================
    # УГАДАЙ ЖИВОТНОЕ
    # =================================

    if search in ("угадай животное", "животное", "животные"):
        gid = create_animal_game(query.from_user)

        results.append(InlineQueryResultArticle(
            id=gid,
            title="🐾 Угадай животное",
            description="24 животных, 4 в ряд",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "🐾 УГАДАЙ ЖИВОТНОЕ\n\n"
                    f"👤 Вызов от: {player_name(query.from_user)}\n\n"
                    "⚔️ Ожидаем второго игрока!"
                )
            ),
            reply_markup=animal_join_keyboard(gid)
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # =================================
    # КАМЕНЬ, НОЖНИЦЫ, БУМАГА
    # =================================

    gid = new_id()

    games[gid] = {
        "type": "rps",
        "moves": {},
        "names": {},
        "created": time.time()
    }

    results.append(InlineQueryResultArticle(
        id=gid,
        title="✊ Камень, ножницы, бумага",
        description="Играй с другом",
        input_message_content=InputTextMessageContent(
            message_text=(
                "✊ КАМЕНЬ, НОЖНИЦЫ, БУМАГА\n\n"
                "Оба игрока выбирают ход.\n"
                "Выборы раскроются одновременно!"
            )
        ),
        reply_markup=rps_keyboard(gid)
    ))

    # =================================
    # КРЕСТИКИ-НОЛИКИ
    # =================================

    gid = new_id()

    games[gid] = {
        "type": "ttt",
        "board": [""] * 9,
        "players": {},
        "names": {},
        "turn": "X",
        "created": time.time()
    }

    results.append(InlineQueryResultArticle(
        id=gid,
        title="❌ Крестики-нолики",
        description="Играй с другом",
        input_message_content=InputTextMessageContent(
            message_text=(
                "❌ КРЕСТИКИ-НОЛИКИ\n\n"
                "Первый игрок будет ❌, второй — ⭕.\n"
                "Нажмите на клетку, чтобы сделать ход."
            )
        ),
        reply_markup=ttt_keyboard(gid, [""] * 9)
    ))

    # =================================
    # ЖИВОТНЫЕ
    # =================================

    gid = create_animal_game(query.from_user)

    results.append(InlineQueryResultArticle(
        id=gid,
        title="🐾 Угадай животное",
        description="24 животных, 4 в ряд",
        input_message_content=InputTextMessageContent(
            message_text=(
                "🐾 УГАДАЙ ЖИВОТНОЕ\n\n"
                f"👤 Вызов от: {player_name(query.from_user)}\n"
                "⚔️ Ожидаем второго игрока!"
            )
        ),
        reply_markup=animal_join_keyboard(gid)
    ))

    # =================================
    # КУБИКИ
    # =================================

    gid = new_id()

    games[gid] = {
        "type": "dice",
        "owner": query.from_user.id,
        "owner_name": player_name(query.from_user),
        "opponent": None,
        "opponent_name": None,
        "rolls": {},
        "created": time.time()
    }

    results.append(InlineQueryResultArticle(
        id=gid,
        title="🎲 Дуэль на кубиках",
        description="Сразись с другом",
        input_message_content=InputTextMessageContent(
            message_text=(
                "🎲 ДУЭЛЬ НА КУБИКАХ\n\n"
                f"👤 Создатель: {player_name(query.from_user)}\n"
                "⚔️ Создатель ждёт соперника!"
            )
        ),
        reply_markup=dice_join_keyboard(gid)
    ))

    # =================================
    # ОРЁЛ ИЛИ РЕШКА
    # =================================

    gid = new_id()

    games[gid] = {
        "type": "coin",
        "owner": query.from_user.id,
        "owner_name": player_name(query.from_user),
        "opponent": None,
        "opponent_name": None,
        "choice": None,
        "finished": False,
        "created": time.time()
    }

    results.append(InlineQueryResultArticle(
        id=gid,
        title="🪙 Орёл или решка",
        description="Вызови друга на дуэль",
        input_message_content=InputTextMessageContent(
            message_text=(
                "🪙 ОРЁЛ ИЛИ РЕШКА\n\n"
                f"👤 Игрок: {player_name(query.from_user)}\n"
                "⚔️ Ожидаем соперника!"
            )
        ),
        reply_markup=coin_join_keyboard(gid)
    ))

    await query.answer(results, cache_time=0, is_personal=True)


# =====================================
# СЕКРЕТНАЯ КОРОБКА
# =====================================

@dp.callback_query(F.data.startswith("b:"))
async def open_box(call: CallbackQuery):
    try:
        _, gid = call.data.split(":")
    except ValueError:
        await call.answer("Ошибка коробки.")
        return

    async with game_lock:
        game = games.get(gid)

        if not game or game["type"] != "box":
            await call.answer(
                "Коробка уже недоступна.",
                show_alert=True
            )
            return

        if game["opened"]:
            await call.answer(
                "Коробка уже открыта!",
                show_alert=True
            )
            return

        # Проверяем адресата персональной коробки

        if game["private"]:
            username = call.from_user.username

            if not username or username.lower() != game["target_username"]:
                await call.answer(
                    "⛔ Вам нельзя это смотреть!",
                    show_alert=True
                )
                return

        secret = game["secret"]
        private_box = game["private"]

        game["opened"] = True

    if private_box:
        # Секрет видит только нажавший адресат.
        await call.answer(
            "🎁 ТВОЯ СЕКРЕТНАЯ КОРОБКА\n\n" + secret,
            show_alert=True
        )

        # В общем чате секрет не показываем.
        await safe_edit(
            call,
            "📦 СЕКРЕТНАЯ КОРОБКА\n\n"
            "🔓 Адресат открыл свою коробку!\n"
            "🔒 Содержимое осталось секретным."
        )

    else:
        # Обычная коробка открывается для всех.
        await safe_edit(
            call,
            "🎁 КОРОБКА ОТКРЫТА!\n\n"
            f"{secret}\n\n"
            "📦 Секрет раскрыт!"
        )

        await call.answer("Коробка открыта!")


# =====================================
# КАМЕНЬ, НОЖНИЦЫ, БУМАГА
# =====================================

def rps_winner(a, b):
    if a == b:
        return None

    wins = {
        "rock": "scissors",
        "scissors": "paper",
        "paper": "rock"
    }

    return 0 if wins[a] == b else 1


@dp.callback_query(F.data.startswith("r:"))
async def rps_game(call: CallbackQuery):
    try:
        _, gid, move = call.data.split(":")
    except ValueError:
        await call.answer("Неверный ход.")
        return

    async with game_lock:
        game = games.get(gid)

        if not game or game["type"] != "rps":
            await call.answer("Игра завершена.", show_alert=True)
            return

        if move not in ("rock", "paper", "scissors"):
            await call.answer("Неверный ход.")
            return

        user = call.from_user.id

        if user in game["moves"]:
            await call.answer("Ты уже сделал ход!")
            return

        if len(game["moves"]) >= 2:
            await call.answer("Игра завершена.")
            return

        game["moves"][user] = move
        game["names"][user] = player_name(call.from_user)

        if len(game["moves"]) == 1:
            await call.answer("Ход принят! Он скрыт.")

            await safe_edit(
                call,
                "✊ ИГРА ИДЁТ\n\n"
                f"✅ Ход сделал: {player_name(call.from_user)}\n"
                "⏳ Ожидаем второго игрока...",
                rps_keyboard(gid)
            )
            return

        players = list(game["moves"])
        first_id, second_id = players

        first = game["moves"][first_id]
        second = game["moves"][second_id]

        names = {
            "rock": "✊ Камень",
            "paper": "✋ Бумага",
            "scissors": "✌️ Ножницы"
        }

        winner_index = rps_winner(first, second)

        text = (
            "🏁 ИГРА ЗАВЕРШЕНА!\n\n"
            f"{game['names'][first_id]}: {names[first]}\n"
            f"{game['names'][second_id]}: {names[second]}\n"
        )

        if winner_index is None:
            text += draw_text()
        else:
            winner_id = players[winner_index]
            winner_name = game["names"][winner_id]
            text += f"\n🏆 Победил {winner_name}!"

        await safe_edit(call, text)
        games.pop(gid, None)

        await call.answer("Игра завершена!")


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
    try:
        _, gid, cell_text = call.data.split(":")
        cell = int(cell_text)
    except ValueError:
        await call.answer("Неверная клетка.")
        return

    async with game_lock:
        game = games.get(gid)

        if not game or game["type"] != "ttt":
            await call.answer("Игра завершена.", show_alert=True)
            return

        if not 0 <= cell <= 8:
            await call.answer("Неверная клетка.")
            return

        user = call.from_user.id
        players = game["players"]
        names = game["names"]

        if user not in players:
            if len(players) >= 2:
                await call.answer(
                    "Уже играют два человека.",
                    show_alert=True
                )
                return

            symbol = "X" if len(players) == 0 else "O"
            players[user] = symbol
            names[user] = player_name(call.from_user)

        symbol = players[user]

        if symbol != game["turn"]:
            await call.answer("Сейчас ход другого игрока.")
            return

        board = game["board"]

        if board[cell]:
            await call.answer("Клетка уже занята.")
            return

        board[cell] = "❌" if symbol == "X" else "⭕"

        winner = check_winner([
            "X" if value == "❌"
            else "O" if value == "⭕"
            else ""
            for value in board
        ])

        if winner:
            winner_id = next(
                uid for uid, value in players.items()
                if value == winner
            )

            winner_name = names[winner_id]

            await safe_edit(
                call,
                "🏆 КРЕСТИКИ-НОЛИКИ ЗАВЕРШЕНЫ!\n\n"
                f"Победил: {winner_name}"
            )

            games.pop(gid, None)
            await call.answer("Победа!")
            return

        if all(board):
            await safe_edit(
                call,
                "🤝 КРЕСТИКИ-НОЛИКИ\n\n"
                "Игра закончилась ничьей!"
            )

            games.pop(gid, None)
            await call.answer("Ничья!")
            return

        game["turn"] = "O" if symbol == "X" else "X"

        next_id = next(
            (
                uid for uid, value in players.items()
                if value == game["turn"]
            ),
            None
        )

        turn_text = (
            names[next_id]
            if next_id
            else "ожидаем второго игрока"
        )

        await safe_edit(
            call,
            "❌ КРЕСТИКИ-НОЛИКИ\n\n"
            f"Ход: {turn_text}",
            ttt_keyboard(gid, board)
        )

        await call.answer("Ход сделан!")


# =====================================
# УГАДАЙ ЖИВОТНОЕ
# =====================================

@dp.callback_query(F.data.startswith("a:"))
async def animal_game(call: CallbackQuery):
    parts = call.data.split(":")

    if len(parts) < 3:
        await call.answer("Неверная команда.")
        return

    gid = parts[1]
    action = parts[2]
    user = call.from_user.id

    async with game_lock:
        game = games.get(gid)

        if not game or game["type"] != "animal":
            await call.answer("Игра завершена.", show_alert=True)
            return

        if action == "join":
            if user == game["owner"]:
                await call.answer("Нельзя принять собственный вызов!")
                return

            if game["guesser"] is not None:
                await call.answer(
                    "Игру уже принял другой игрок!",
                    show_alert=True
                )
                return

            game["guesser"] = user
            game["guesser_name"] = player_name(call.from_user)

            await safe_edit(
                call,
                "🐾 ВЫЗОВ ПРИНЯТ!\n\n"
                f"🧠 Загадывает: {game['owner_name']}\n"
                f"🔎 Угадывает: {game['guesser_name']}\n\n"
                "Первый игрок, выбери животное из списка.\n"
                "Твой выбор будет скрыт от соперника.",
                animal_pick_keyboard(gid)
            )

            await call.answer("Ты принял вызов!")
            return

        if game["guesser"] is None:
            await call.answer(
                "Сначала дождись соперника.",
                show_alert=True
            )
            return

        if action == "pick":
            if user != game["owner"]:
                await call.answer(
                    "Животное выбирает первый игрок.",
                    show_alert=True
                )
                return

            if game["selected"]:
                await call.answer("Животное уже выбрано.")
                return

            try:
                index = int(parts[3])
            except (IndexError, ValueError):
                await call.answer("Неверное животное.")
                return

            if not 0 <= index < len(ANIMALS):
                await call.answer("Неверное животное.")
                return

            game["animal"] = index
            game["selected"] = True

            await safe_edit(
                call,
                animal_status(game)
                + "\n\n🎯 Животное загадано! Начинайте задавать вопросы.",
                animal_play_keyboard(gid, game)
            )

            await call.answer("Животное загадано!")
            return

        if not game["selected"]:
            await call.answer(
                "Сначала первый игрок должен выбрать животное.",
                show_alert=True
            )
            return

        if action in ("yes", "no"):
            if user != game["owner"]:
                await call.answer(
                    "Только загадавший отвечает на вопросы.",
                    show_alert=True
                )
                return

            answer = "Да" if action == "yes" else "Нет"

            game["last_answer"] = answer
            game["questions"] += 1

            await safe_edit(
                call,
                animal_status(game),
                animal_play_keyboard(gid, game)
            )

            await call.answer(f"Ответ «{answer}» отправлен!")
            return

        if action == "remove":
            if user != game["guesser"]:
                await call.answer(
                    "Убирать животных может только угадывающий.",
                    show_alert=True
                )
                return

            try:
                index = int(parts[3])
            except (IndexError, ValueError):
                await call.answer("Неверный номер животного.")
                return

            if not 0 <= index < len(ANIMALS):
                await call.answer("Неверное животное.")
                return

            if index not in game["remaining"]:
                await call.answer("Это животное уже убрано.")
                return

            game["remaining"].remove(index)

            if index == game["animal"]:
                emoji, name = ANIMALS[game["animal"]]

                text = (
                    "😢 ИГРА ОКОНЧЕНА!\n\n"
                    f"Загадано было: {emoji} {name}\n\n"
                    "Угадывающий убрал загаданное животное.\n"
                    f"🏆 Победил {game['owner_name']}!"
                )

                await safe_edit(call, text)
                games.pop(gid, None)

                await call.answer(
                    "Ты убрал загаданное животное!",
                    show_alert=True
                )
                return

            if len(game["remaining"]) == 1:
                emoji, name = ANIMALS[game["animal"]]

                text = (
                    "🏆 ПОБЕДА!\n\n"
                    f"🎯 Правильный ответ: {emoji} {name}\n\n"
                    f"Победил {game['guesser_name']}!"
                )

                await safe_edit(call, text)
                games.pop(gid, None)

                await call.answer("Ты победил!")
                return

            await safe_edit(
                call,
                animal_status(game),
                animal_play_keyboard(gid, game)
            )

            await call.answer("Животное убрано!")
            return

        await call.answer("Неизвестное действие.")


# =====================================
# КУБИКИ
# =====================================

@dp.callback_query(F.data.startswith("d:"))
async def dice_game(call: CallbackQuery):
    try:
        _, gid, action = call.data.split(":")
    except ValueError:
        await call.answer("Неверная команда.")
        return

    async with game_lock:
        game = games.get(gid)

        if not game or game["type"] != "dice":
            await call.answer("Игра завершена.", show_alert=True)
            return

        user = call.from_user.id

        if action == "join":
            if user == game["owner"]:
                await call.answer("Нельзя принять собственный батл.")
                return

            if game["opponent"] is not None:
                await call.answer("Батл уже принят!", show_alert=True)
                return

            game["opponent"] = user
            game["opponent_name"] = player_name(call.from_user)

            await safe_edit(
                call,
                "🎲 ДУЭЛЬ НА КУБИКАХ\n\n"
                f"Первый игрок: {game['owner_name']}\n"
                f"Второй игрок: {game['opponent_name']}\n\n"
                "Каждый должен бросить кубик.\n"
                "У кого число больше — тот победил!",
                dice_roll_keyboard(gid)
            )

            await call.answer("Ты принял батл!")
            return

        if action == "roll":
            if game["opponent"] is None:
                await call.answer("Сначала дождись соперника!")
                return

            if user not in (game["owner"], game["opponent"]):
                await call.answer(
                    "Ты не участвуешь в батле!",
                    show_alert=True
                )
                return

            if user in game["rolls"]:
                await call.answer("Ты уже бросил кубик!")
                return

            game["rolls"][user] = random.randint(1, 6)
            await call.answer("🎲 Кубик брошен!")

            if len(game["rolls"]) == 1:
                await safe_edit(
                    call,
                    "🎲 ДУЭЛЬ ИДЁТ!\n\n"
                    f"✅ {player_name(call.from_user)} уже бросил кубик.\n"
                    "⏳ Ждём второго игрока...",
                    dice_roll_keyboard(gid)
                )
                return

            first = game["rolls"][game["owner"]]
            second = game["rolls"][game["opponent"]]

            text = (
                "🎲 РЕЗУЛЬТАТ ДУЭЛИ\n\n"
                f"{game['owner_name']}: 🎲 {first}\n"
                f"{game['opponent_name']}: 🎲 {second}\n"
            )

            if first > second:
                text += f"\n🏆 Победил {game['owner_name']}!"
            elif second > first:
                text += f"\n🏆 Победил {game['opponent_name']}!"
            else:
                text += draw_text()

            await safe_edit(call, text)
            games.pop(gid, None)
            return

        await call.answer("Неизвестное действие.")


# =====================================
# ОРЁЛ ИЛИ РЕШКА
# =====================================

@dp.callback_query(F.data.startswith("c:"))
async def coin_game(call: CallbackQuery):
    try:
        _, gid, action = call.data.split(":")
    except ValueError:
        await call.answer("Неверная команда.")
        return

    user = call.from_user.id

    if action == "join":
        async with game_lock:
            game = games.get(gid)

            if not game or game["type"] != "coin":
                await call.answer("Игра завершена.", show_alert=True)
                return

            if user == game["owner"]:
                await call.answer("Нельзя принять собственный вызов!")
                return

            if game["opponent"] is not None:
                await call.answer("Вызов уже принят!", show_alert=True)
                return

            game["opponent"] = user
            game["opponent_name"] = player_name(call.from_user)

            owner_name = game["owner_name"]
            opponent_name = game["opponent_name"]

        await safe_edit(
            call,
            "🪙 ОРЁЛ ИЛИ РЕШКА\n\n"
            f"👤 Первый игрок: {owner_name}\n"
            f"👤 Второй игрок: {opponent_name}\n\n"
            "🎯 Первый игрок выбирает сторону монетки!",
            coin_choose_keyboard(gid)
        )

        await call.answer("Ты принял вызов!")
        return

    if action in ("heads", "tails"):
        async with game_lock:
            game = games.get(gid)

            if not game or game["type"] != "coin":
                await call.answer("Игра завершена.", show_alert=True)
                return

            if game["opponent"] is None:
                await call.answer("Сначала дождись соперника!")
                return

            if user != game["owner"]:
                await call.answer(
                    "Выбирать сторону может первый игрок!",
                    show_alert=True
                )
                return

            if game["finished"]:
                await call.answer("Бросок уже сделан!")
                return

            game["finished"] = True
            game["choice"] = action

            result = random.choice(["heads", "tails"])

            owner_name = game["owner_name"]
            opponent_name = game["opponent_name"]

        await call.answer("🪙 Кидаем...")

        await safe_edit(
            call,
            "🪙 ОРЁЛ ИЛИ РЕШКА\n\n"
            f"{owner_name} против {opponent_name}\n\n"
            "🪙 Кидаем..."
        )

        await asyncio.sleep(2)

        if result == action:
            winner_name = owner_name
        else:
            winner_name = opponent_name

        result_text = (
            "🪙 РЕЗУЛЬТАТ БРОСКА!\n\n"
            f"🎯 Первый игрок выбрал: "
            f"{'Орёл 🪙' if action == 'heads' else 'Решка ⚫'}\n\n"
            f"Выпало: "
            f"{'🪙 ОРЁЛ' if result == 'heads' else '⚫ РЕШКА'}\n\n"
            f"🏆 Победитель: {winner_name}!"
        )

        await safe_edit(call, result_text)

        async with game_lock:
            games.pop(gid, None)

        return

    await call.answer("Неизвестное действие.")


# =====================================
# КОМАНДА START
# =====================================

@dp.message(CommandStart())
async def start_command(message: Message):
    await message.answer(
        "🎮 Добро пожаловать в UGRAX Games!\n\n"
        "Играй с друзьями в мини-игры.\n\n"
        "📋 Открой любое сообщение и напиши:\n"
        "@UGRAXGamesBot\n\n"
        "🐾 Животные:\n"
        "@UGRAXGamesBot Угадай животное\n\n"
        "🪙 Орёл или решка:\n"
        "@UGRAXGamesBot орёл\n\n"
        "🎲 Кубики:\n"
        "@UGRAXGamesBot кубики\n\n"
        "📦 Открытая коробка:\n"
        "@UGRAXGamesBot коробка Привет!\n\n"
        "🔒 Личная коробка:\n"
        "@UGRAXGamesBot бокс @username Секрет!"
    )


# =====================================
# ПРОВЕРКА СЕРВЕРА
# =====================================

async def health(request):
    return web.Response(text="UGRAX Games is running!")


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

    print("UGRAX Games запущен!")

    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
