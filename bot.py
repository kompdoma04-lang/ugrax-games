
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
# БОТ
# =====================================

bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}

# Рейтинг
scores = {}
score_names = {}

# Защита от одновременных ходов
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


def get_score(user_id):
    return scores.get(user_id, 0)


def add_score(user_id, amount):
    scores[user_id] = get_score(user_id) + amount
    return scores[user_id]


def register_player(user):
    score_names[user.id] = player_name(user)


def award_winner(winner_id, loser_id):
    winner_score = add_score(winner_id, 1000)
    loser_score = add_score(loser_id, -1)

    return winner_score, loser_score


def result_scores(winner_id, loser_id, winner_name, loser_name):
    winner_score, loser_score = award_winner(
        winner_id,
        loser_id
    )

    return (
        "\n\n🏆 НАЧИСЛЕНИЕ ОЧКОВ\n\n"
        f"🥇 {winner_name}: +1000\n"
        f"⭐ Баланс: {winner_score}\n\n"
        f"🥈 {loser_name}: -1\n"
        f"⭐ Баланс: {loser_score}"
    )


def draw_text():
    return "\n\n🤝 Ничья! Очки не изменились."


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
            raise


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


def animal_keyboard(gid, game):
    rows = []

    if game["guesser"] is None:
        rows.append([
            InlineKeyboardButton(
                text="🐾 Начать игру",
                callback_data=f"a:{gid}:join"
            )
        ])

    rows.append([
        InlineKeyboardButton(
            text="✅ Да",
            callback_data=f"a:{gid}:yes"
        ),
        InlineKeyboardButton(
            text="❌ Нет",
            callback_data=f"a:{gid}:no"
        )
    ])

    buttons = []

    for i, (emoji, name) in enumerate(ANIMALS):
        if i in game["remaining"]:
            label = f"{emoji} {name}"
        else:
            label = f"❌ {name}"

        buttons.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"a:{gid}:x:{i}"
            )
        )

    for i in range(0, len(buttons), 4):
        rows.append(buttons[i:i + 4])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# =====================================
# INLINE-МЕНЮ
# =====================================

@dp.inline_query()
async def inline_games(query: InlineQuery):

    cleanup_games()

    search = query.query.strip().lower()
    results = []

    # ---------------------------------
    # РЕЙТИНГ
    # ---------------------------------

    if search == "рейтинг":

        ranking = sorted(
            scores.items(),
            key=lambda item: item[1],
            reverse=True
        )[:10]

        if ranking:
            text = "🏆 РЕЙТИНГ UGRAX GAMES\n\n"

            for position, (user_id, score) in enumerate(ranking, 1):
                name = score_names.get(user_id, "Игрок")

                text += (
                    f"{position}. {name} — ⭐ {score}\n"
                )

            text += "\n🎮 Играй и набирай очки!"
        else:
            text = (
                "🏆 РЕЙТИНГ UGRAX GAMES\n\n"
                "Пока никто не набрал очки.\n"
                "Сыграй первую игру!"
            )

        results.append(
            InlineQueryResultArticle(
                id=new_id(),
                title="🏆 Рейтинг игроков",
                description="Топ-10 игроков UGRAX Games",
                input_message_content=InputTextMessageContent(
                    message_text=text
                )
            )
        )

        await query.answer(
            results,
            cache_time=0,
            is_personal=True
        )
        return

    # ---------------------------------
    # УГАДАЙ ЖИВОТНОЕ
    # ---------------------------------

    if search == "угадай животное":

        for i, (emoji, name) in enumerate(ANIMALS):
            gid = new_id()

            game = {
                "type": "animal",
                "animal": i,
                "owner": query.from_user.id,
                "owner_name": player_name(query.from_user),
                "guesser": None,
                "guesser_name": None,
                "remaining": set(range(len(ANIMALS))),
                "last_answer": None,
                "questions": 0,
                "created": time.time()
            }

            register_player(query.from_user)
            games[gid] = game

            results.append(
                InlineQueryResultArticle(
                    id=gid,
                    title=f"{emoji} Загадать: {name}",
                    description="Загадай животное тайно и отправь игру другу",
                    input_message_content=InputTextMessageContent(
                        message_text=(
                            "🐾 УГАДАЙ ЖИВОТНОЕ — НАОБОРОТ!\n\n"
                            f"👤 Загадывает: {game['owner_name']}\n"
                            "⏳ Ожидаем второго игрока.\n\n"
                            "Загадавший отвечает на вопросы кнопками "
                            "«Да» и «Нет».\n"
                            "Второй игрок убирает неподходящих животных.\n\n"
                            "🎯 Оставь только одно животное!"
                        )
                    ),
                    reply_markup=animal_keyboard(gid, game)
                )
            )

        await query.answer(
            results,
            cache_time=0,
            is_personal=True
        )
        return

    # ---------------------------------
    # КУБИК
    # ---------------------------------

    if search in ("кубик", "кубики", "dice"):

        gid = new_id()
        register_player(query.from_user)

        games[gid] = {
            "type": "dice",
            "owner": query.from_user.id,
            "owner_name": player_name(query.from_user),
            "opponent": None,
            "opponent_name": None,
            "rolls": {},
            "created": time.time()
        }

        results.append(
            InlineQueryResultArticle(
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
            )
        )

        await query.answer(
            results,
            cache_time=0,
            is_personal=True
        )
        return

    # ---------------------------------
    # ОСНОВНОЕ МЕНЮ
    # ---------------------------------

    # Камень, ножницы, бумага

    gid = new_id()

    games[gid] = {
        "type": "rps",
        "moves": {},
        "names": {},
        "created": time.time()
    }

    results.append(
        InlineQueryResultArticle(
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
        )
    )

    # Крестики-нолики

    gid = new_id()

    games[gid] = {
        "type": "ttt",
        "board": [""] * 9,
        "players": {},
        "names": {},
        "turn": "X",
        "created": time.time()
    }

    results.append(
        InlineQueryResultArticle(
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
        )
    )

    await query.answer(
        results,
        cache_time=0,
        is_personal=True
    )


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

    _, gid, move = call.data.split(":")
    user = call.from_user.id

    async with game_lock:

        game = games.get(gid)

        if not game or game["type"] != "rps":
            await call.answer("Игра завершена.", show_alert=True)
            return

        if move not in ("rock", "paper", "scissors"):
            await call.answer("Неверный ход.")
            return

        if user in game["moves"]:
            await call.answer("Ты уже сделал ход!")
            return

        if len(game["moves"]) >= 2:
            await call.answer("Игра завершена.")
            return

        register_player(call.from_user)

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

        players = list(game["moves"].keys())

        first_id = players[0]
        second_id = players[1]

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
            loser_id = players[1 - winner_index]

            winner_name = game["names"][winner_id]
            loser_name = game["names"][loser_id]

            text += (
                f"\n🏆 Победил {winner_name}!"
                + result_scores(
                    winner_id,
                    loser_id,
                    winner_name,
                    loser_name
                )
            )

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

    _, gid, cell_text = call.data.split(":")
    user = call.from_user.id

    try:
        cell = int(cell_text)
    except ValueError:
        await call.answer("Неверная клетка.")
        return

    async with game_lock:

        game = games.get(gid)

        if not game or game["type"] != "ttt":
            await call.answer("Игра завершена.", show_alert=True)
            return

        if cell < 0 or cell > 8:
            await call.answer("Неверная клетка.")
            return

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
            register_player(call.from_user)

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
            "X" if value == "❌" else "O" if value == "⭕" else ""
            for value in board
        ])

        if winner:

            winner_id = next(
                uid for uid, value in players.items()
                if value == winner
            )

            loser_id = next(
                uid for uid in players
                if uid != winner_id
            )

            winner_name = names[winner_id]
            loser_name = names[loser_id]

            text = (
                "🏆 КРЕСТИКИ-НОЛИКИ ЗАВЕРШЕНЫ!\n\n"
                f"Победил: {winner_name}\n"
                + result_scores(
                    winner_id,
                    loser_id,
                    winner_name,
                    loser_name
                )
            )

            await safe_edit(call, text)
            games.pop(gid, None)
            await call.answer("Победа!")
            return

        if all(board):
            await safe_edit(
                call,
                "🤝 КРЕСТИКИ-НОЛИКИ\n\n"
                "Игра закончилась ничьей!"
                + draw_text()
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

        if next_id is None:
            turn_text = "ожидаем второго игрока"
        else:
            turn_text = names[next_id]

        await safe_edit(
            call,
            "❌ КРЕСТИКИ-НОЛИКИ\n\n"
            f"Ход: {turn_text}",
            ttt_keyboard(gid, board)
        )

        await call.answer("Ход сделан!")


# =====================================
# УГАДАЙ ЖИВОТНОЕ — НАОБОРОТ
# =====================================

@dp.callback_query(F.data.startswith("a:"))
async def animal_game(call: CallbackQuery):

    parts = call.data.split(":")
    gid = parts[1]
    action = parts[2]
    user = call.from_user.id

    async with game_lock:

        game = games.get(gid)

        if not game or game["type"] != "animal":
            await call.answer("Игра завершена.", show_alert=True)
            return

        # Принять игру

        if action == "join":

            if user == game["owner"]:
                await call.answer(
                    "Ты загадал животное. Играть должен другой человек!",
                    show_alert=True
                )
                return

            if game["guesser"] is not None:
                await call.answer(
                    "Игру уже принял другой игрок.",
                    show_alert=True
                )
                return

            game["guesser"] = user
            game["guesser_name"] = player_name(call.from_user)

            register_player(call.from_user)

            await safe_edit(
                call,
                "🐾 УГАДАЙ ЖИВОТНОЕ — НАОБОРОТ!\n\n"
                f"🧠 Загадывает: {game['owner_name']}\n"
                f"🔎 Угадывает: {game['guesser_name']}\n\n"
                "Задавай вопросы в чате.\n"
                "Загадавший отвечает кнопками «Да» и «Нет».\n"
                "Убирай неподходящих животных.\n\n"
                "🎯 Оставь одно животное!",
                animal_keyboard(gid, game)
            )

            await call.answer("Ты присоединился к игре!")
            return

        if game["guesser"] is None:
            await call.answer(
                "Сначала дождись второго игрока.",
                show_alert=True
            )
            return

        # Ответ Да / Нет

        if action in ("yes", "no"):

            if user != game["owner"]:
                await call.answer(
                    "Только загадавший может отвечать!",
                    show_alert=True
                )
                return

            answer = "Да" if action == "yes" else "Нет"

            game["last_answer"] = answer
            game["questions"] += 1

            await safe_edit(
                call,
                "🐾 УГАДАЙ ЖИВОТНОЕ — НАОБОРОТ!\n\n"
                f"🧠 Загадывает: {game['owner_name']}\n"
                f"🔎 Угадывает: {game['guesser_name']}\n\n"
                f"💬 Последний ответ: {answer}\n"
                f"❓ Вопросов задано: {game['questions']}\n\n"
                "Убирай неподходящих животных!",
                animal_keyboard(gid, game)
            )

            await call.answer(f"Ответ «{answer}» отправлен!")
            return

        # Удаление животного

        if action == "x":

            if user != game["guesser"]:
                await call.answer(
                    "Убирать животных может только угадывающий!",
                    show_alert=True
                )
                return

            if len(parts) != 4:
                await call.answer("Неверная команда.")
                return

            try:
                index = int(parts[3])
            except ValueError:
                await call.answer("Неверный номер животного.")
                return

            if index < 0 or index >= len(ANIMALS):
                await call.answer("Неверное животное.")
                return

            if index not in game["remaining"]:
                await call.answer("Это животное уже убрано.")
                return

            game["remaining"].remove(index)

            # Угадывающий убрал загаданное животное

            if index == game["animal"]:

                emoji, name = ANIMALS[game["animal"]]

                winner_id = game["owner"]
                loser_id = game["guesser"]

                text = (
                    "😢 ИГРА ОКОНЧЕНА!\n\n"
                    f"Загадано было: {emoji} {name}\n\n"
                    "Ты убрал загаданное животное.\n"
                    f"🏆 Победил {game['owner_name']}!"
                    + result_scores(
                        winner_id,
                        loser_id,
                        game["owner_name"],
                        game["guesser_name"]
                    )
                )

                await safe_edit(call, text)
                games.pop(gid, None)

                await call.answer(
                    "Ты убрал загаданное животное!",
                    show_alert=True
                )
                return

            # Осталось одно животное — победа

            if len(game["remaining"]) == 1:

                emoji, name = ANIMALS[game["animal"]]

                winner_id = game["guesser"]
                loser_id = game["owner"]

                text = (
                    "🏆 ПОБЕДА!\n\n"
                    f"🎯 Правильный ответ: {emoji} {name}\n\n"
                    f"Победил {game['guesser_name']}!"
                    + result_scores(
                        winner_id,
                        loser_id,
                        game["guesser_name"],
                        game["owner_name"]
                    )
                )

                await safe_edit(call, text)
                games.pop(gid, None)

                await call.answer("Ты победил!")
                return

            await safe_edit(
                call,
                "🐾 УГАДАЙ ЖИВОТНОЕ — НАОБОРОТ!\n\n"
                f"🧠 Загадывает: {game['owner_name']}\n"
                f"🔎 Угадывает: {game['guesser_name']}\n\n"
                f"💬 Последний ответ: {game['last_answer'] or 'Пока нет'}\n"
                f"❓ Вопросов задано: {game['questions']}\n"
                f"🐾 Осталось животных: {len(game['remaining'])}\n\n"
                "Продолжай задавать вопросы и убирать лишних!",
                animal_keyboard(gid, game)
            )

            await call.answer("Животное убрано!")
            return

        await call.answer("Неизвестное действие.")


# =====================================
# КУБИКИ
# =====================================

@dp.callback_query(F.data.startswith("d:"))
async def dice_game(call: CallbackQuery):

    _, gid, action = call.data.split(":")
    user = call.from_user.id

    async with game_lock:

        game = games.get(gid)

        if not game or game["type"] != "dice":
            await call.answer("Игра завершена.", show_alert=True)
            return

        # Принять батл

        if action == "join":

            if user == game["owner"]:
                await call.answer("Нельзя принять собственный батл.")
                return

            if game["opponent"] is not None:
                await call.answer("Батл уже принят!", show_alert=True)
                return

            game["opponent"] = user
            game["opponent_name"] = player_name(call.from_user)

            register_player(call.from_user)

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

        # Бросок кубика

        if action == "roll":

            if user not in (game["owner"], game["opponent"]):
                await call.answer(
                    "Ты не участвуешь в батле!",
                    show_alert=True
                )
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

            if first > second:
                winner_id = game["owner"]
                loser_id = game["opponent"]
            elif second > first:
                winner_id = game["opponent"]
                loser_id = game["owner"]
            else:
                winner_id = None
                loser_id = None

            text = (
                "🎲 РЕЗУЛЬТАТ ДУЭЛИ\n\n"
                f"{game['owner_name']}: 🎲 {first}\n"
                f"{game['opponent_name']}: 🎲 {second}\n"
            )

            if winner_id is None:
                text += draw_text()
            else:
                winner_name = (
                    game["owner_name"]
                    if winner_id == game["owner"]
                    else game["opponent_name"]
                )

                loser_name = (
                    game["opponent_name"]
                    if loser_id == game["opponent"]
                    else game["owner_name"]
                )

                text += (
                    f"\n🏆 Победил {winner_name}!"
                    + result_scores(
                        winner_id,
                        loser_id,
                        winner_name,
                        loser_name
                    )
                )

            await safe_edit(call, text)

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
        "🐾 Для животных:\n"
        "@UGRAXGamesBot Угадай животное\n\n"
        "🏆 Для рейтинга:\n"
        "@UGRAXGamesBot рейтинг"
    )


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
