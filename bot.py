
import os
import asyncio
import random
import uuid
import time
import sqlite3
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    Message,
)
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramBadRequest
from aiogram.webhook.aiohttp_server import (
    SimpleRequestHandler,
    setup_application,
)


# =============== SETTINGS ===============

TOKEN = os.getenv("BOT_TOKEN")
BASE_URL = os.getenv("WEBHOOK_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL")
SECRET = os.getenv("WEBHOOK_SECRET")

WEBHOOK_PATH = "/telegram-webhook"

# Срок жизни коробки — 3 часа
GAME_TTL = 3 * 60 * 60

# Для Render с Persistent Disk укажи:
# BOX_DB_PATH=/var/data/boxes.db
DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not BASE_URL:
    raise RuntimeError("WEBHOOK_BASE_URL is missing")

if not SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing")


bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}


# =============== DATABASE ===============

def db_connect():
    return sqlite3.connect(DB_PATH)


def init_database():
    db_file = Path(DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    with db_connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS boxes (
                id TEXT PRIMARY KEY,
                secret TEXT NOT NULL,
                target TEXT,
                private INTEGER NOT NULL,
                created REAL NOT NULL,
                expires REAL NOT NULL
            )
        """)

        db.commit()

    print("Boxes database initialized!")


def create_box(gid, secret_text, private=False, target=None):
    now = time.time()

    with db_connect() as db:
        db.execute("""
            INSERT INTO boxes
            (id, secret, target, private, created, expires)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            gid,
            secret_text,
            target,
            1 if private else 0,
            now,
            now + GAME_TTL,
        ))

        db.commit()


def get_box(gid):
    now = time.time()

    with db_connect() as db:
        row = db.execute("""
            SELECT id, secret, target, private, created, expires
            FROM boxes
            WHERE id = ?
        """, (gid,)).fetchone()

        if not row:
            return None

        if now >= row[5]:
            db.execute("DELETE FROM boxes WHERE id = ?", (gid,))
            db.commit()
            return None

        return {
            "id": row[0],
            "secret": row[1],
            "target": row[2],
            "private": bool(row[3]),
            "created": row[4],
            "expires": row[5],
        }


def delete_box(gid):
    with db_connect() as db:
        db.execute("DELETE FROM boxes WHERE id = ?", (gid,))
        db.commit()


def format_remaining(expires):
    seconds = max(0, int(expires - time.time()))

    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60

    if hours:
        return f"{hours} ч. {minutes} мин."

    if minutes:
        return f"{minutes} мин. {secs} сек."

    return f"{secs} сек."


# =============== HELPERS ===============

def new_id():
    return uuid.uuid4().hex[:8]


def player_name(user):
    return user.full_name or user.username or "Игрок"


def get_game(gid):
    game = games.get(gid)

    if not game:
        return None

    if time.time() - game["created"] > GAME_TTL:
        games.pop(gid, None)
        return None

    return game


def make_article(gid, title, description, text, keyboard=None):
    return InlineQueryResultArticle(
        id=gid,
        title=title,
        description=description,
        input_message_content=InputTextMessageContent(
            message_text=text
        ),
        reply_markup=keyboard,
    )


async def safe_edit(call, text, keyboard=None):
    if not call.inline_message_id:
        return

    try:
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=text,
            reply_markup=keyboard,
        )
    except TelegramBadRequest:
        pass


def join_keyboard(prefix, gid, label="🎮 Присоединиться"):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text=label,
            callback_data=f"{prefix}:join:{gid}"
        )
    ]])


# =============== KEYBOARDS ===============

def rps_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🪨 Камень",
            callback_data=f"r:pick:{gid}:rock"
        ),
        InlineKeyboardButton(
            text="📄 Бумага",
            callback_data=f"r:pick:{gid}:paper"
        ),
        InlineKeyboardButton(
            text="✂️ Ножницы",
            callback_data=f"r:pick:{gid}:scissors"
        ),
    ]])


def ttt_keyboard(gid, board):
    buttons = []

    for i, value in enumerate(board):
        buttons.append(
            InlineKeyboardButton(
                text=value or "▫️",
                callback_data=f"t:move:{gid}:{i}"
            )
        )

    return InlineKeyboardMarkup(inline_keyboard=[
        buttons[0:3],
        buttons[3:6],
        buttons[6:9],
    ])


def coin_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🦅 Орёл",
            callback_data=f"c:pick:{gid}:heads"
        ),
        InlineKeyboardButton(
            text="🌑 Решка",
            callback_data=f"c:pick:{gid}:tails"
        ),
    ]])


ANIMALS = [
    "🐶 Собака", "🐱 Кошка", "🐻 Медведь", "🦊 Лиса",
    "🐺 Волк", "🐰 Кролик", "🦁 Лев", "🐯 Тигр",
    "🐸 Лягушка", "🐵 Обезьяна", "🐼 Панда", "🐨 Коала",
    "🐮 Корова", "🐷 Свинья", "🐴 Лошадь", "🐘 Слон",
    "🦒 Жираф", "🦓 Зебра", "🐧 Пингвин", "🐬 Дельфин",
]


def animal_keyboard(gid, animals, action):
    rows = []

    for i in range(0, len(animals), 2):
        row = []

        for index in range(i, min(i + 2, len(animals))):
            row.append(
                InlineKeyboardButton(
                    text=animals[index],
                    callback_data=f"a:{action}:{gid}:{index}"
                )
            )

        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


# =============== INLINE MENU ===============

@dp.inline_query()
async def inline_games(query: InlineQuery):
    search = query.query.strip().lower()
    results = []

    # Help: private box
    if search == "бокс":
        results.append(make_article(
            "box_help",
            "📦 Личная коробка",
            "Формат: бокс @username секрет",
            "📦 Создать личную коробку:\n\n"
            "@UGRAXGamesBot бокс @username секрет\n\n"
            "Открыть её сможет только указанный пользователь.\n"
            "⏳ Коробка действует 3 часа."
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # Boxes
    if search.startswith("бокс ") or search.startswith("коробка "):
        parts = query.query.strip().split(maxsplit=2)
        private = parts[0].lower() == "бокс"

        if private:
            if len(parts) < 3 or not parts[1].startswith("@"):
                results.append(make_article(
                    "box_error",
                    "❗ Неправильный формат",
                    "Нужно: бокс @username секрет",
                    "Пример:\n@UGRAXGamesBot бокс @username Привет!"
                ))
            else:
                target = parts[1][1:].lower()
                secret_text = parts[2][:160]
                gid = new_id()

                create_box(
                    gid,
                    secret_text,
                    private=True,
                    target=target,
                )

                results.append(make_article(
                    f"box_{gid}",
                    "📦 Личная коробка",
                    f"Открыть сможет только @{target}",
                    "📦 Тебе отправили личную коробку!\n\n"
                    "Нажми кнопку, чтобы открыть её.\n"
                    "⏳ Срок действия — 3 часа.",
                    InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="🔓 Открыть коробку",
                            callback_data=f"b:open:{gid}"
                        )
                    ]])
                ))

        else:
            if len(parts) < 2:
                results.append(make_article(
                    "box_public_help",
                    "📦 Публичная коробка",
                    "Формат: коробка секрет",
                    "Напиши:\n@UGRAXGamesBot коробка твой текст"
                ))
            else:
                secret_text = " ".join(parts[1:])[:160]
                gid = new_id()

                create_box(
                    gid,
                    secret_text,
                    private=False,
                )

                results.append(make_article(
                    f"box_{gid}",
                    "📦 Коробка с сюрпризом",
                    "Нажми, чтобы открыть",
                    "📦 Здесь спрятан сюрприз!\n\n"
                    "⏳ Коробка действует 3 часа.",
                    InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="🔓 Открыть",
                            callback_data=f"b:open:{gid}"
                        )
                    ]])
                ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    # Dice
    if search in ("кубик", "кубики", "dice"):
        gid = new_id()

        games[gid] = {
            "type": "dice",
            "created": time.time(),
            "players": [],
            "rolled": {},
            "names": {},
        }

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Бросок кубика",
            "Кто выбросит больше?",
            "🎲 Бросок кубика!\n\n"
            "Два игрока бросают кубик. У кого число больше — тот победил!",
            join_keyboard("d", gid, "🎲 Играть")
        ))

    # Coin
    elif search in ("орел", "орёл", "решка", "монетка", "монета"):
        gid = new_id()

        games[gid] = {
            "type": "coin",
            "created": time.time(),
            "players": [],
            "names": {},
            "choice": None,
        }

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Выбери сторону монетки",
            "🪙 Орёл или решка!\n\n"
            "Первый игрок выбирает сторону, затем монетка подбрасывается.",
            join_keyboard("c", gid, "🪙 Играть")
        ))

    # Animal
    elif search in ("животное", "животные", "угадай животное"):
        gid = new_id()

        games[gid] = {
            "type": "animal",
            "created": time.time(),
            "players": [],
            "names": {},
            "secret": None,
            "animals": ANIMALS.copy(),
        }

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Один загадывает, другой угадывает",
            "🐾 Угадай животное!\n\n"
            "Первый игрок загадывает животное из списка, "
            "второй пытается его угадать.",
            join_keyboard("a", gid, "🐾 Играть")
        ))

    # Main menu
    elif not search:

        gid = new_id()
        games[gid] = {
            "type": "rps",
            "created": time.time(),
            "players": [],
            "names": {},
            "choices": {},
        }

        results.append(make_article(
            f"rps_{gid}",
            "✊ Камень, ножницы, бумага",
            "Сразись с другим игроком",
            "✊ Камень, ножницы, бумага!\n\n"
            "Два игрока выбирают ход. Побеждает сильнейший!",
            join_keyboard("r", gid, "✊ Играть")
        ))

        gid = new_id()
        games[gid] = {
            "type": "ttt",
            "created": time.time(),
            "players": [],
            "names": {},
            "board": [""] * 9,
            "turn": "X",
        }

        results.append(make_article(
            f"ttt_{gid}",
            "⭕ Крестики-нолики",
            "Игра для двух игроков",
            "⭕ Крестики-нолики!\n\nСобери три символа в ряд!",
            join_keyboard("t", gid, "⭕ Играть")
        ))

        gid = new_id()
        games[gid] = {
            "type": "animal",
            "created": time.time(),
            "players": [],
            "names": {},
            "secret": None,
            "animals": ANIMALS.copy(),
        }

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Загадай животное, а соперник угадает",
            "🐾 Угадай животное!\n\n"
            "Первый игрок загадывает животное, второй угадывает.",
            join_keyboard("a", gid, "🐾 Играть")
        ))

        gid = new_id()
        games[gid] = {
            "type": "dice",
            "created": time.time(),
            "players": [],
            "rolled": {},
            "names": {},
        }

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Кубик",
            "Кто выбросит больше?",
            "🎲 Бросок кубика!\n\nУ кого число больше — тот победил!",
            join_keyboard("d", gid, "🎲 Играть")
        ))

        gid = new_id()
        games[gid] = {
            "type": "coin",
            "created": time.time(),
            "players": [],
            "names": {},
            "choice": None,
        }

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Выбери сторону монетки",
            "🪙 Орёл или решка!\n\nПервый игрок выбирает сторону.",
            join_keyboard("c", gid, "🪙 Играть")
        ))

        results.append(make_article(
            "box_menu",
            "📦 Личная коробка",
            "Секретное сообщение для одного человека",
            "📦 Личная коробка:\n"
            "@UGRAXGamesBot бокс @username секрет\n\n"
            "📦 Обычная коробка:\n"
            "@UGRAXGamesBot коробка секрет\n\n"
            "⏳ Коробки действуют 3 часа."
        ))

    await query.answer(results, cache_time=0, is_personal=True)


# =============== ROCK PAPER SCISSORS ===============

@dp.callback_query(F.data.startswith("r:"))
async def rps_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "rps":
        await call.answer("Игра уже недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    if action == "join":
        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра уже заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                f"✊ Камень, ножницы, бумага!\n\n"
                f"Игрок 1: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                join_keyboard("r", gid, "➕ Присоединиться")
            )
        else:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                f"Игрок 1: {game['names'][game['players'][0]]}\n"
                f"Игрок 2: {game['names'][game['players'][1]]}\n\n"
                "Выбирайте ход!",
                rps_keyboard(gid)
            )

        return

    if action == "pick":
        choice = extra[0]

        if uid not in game["players"]:
            await call.answer("Сначала присоединись к игре.", show_alert=True)
            return

        if len(game["players"]) < 2:
            await call.answer("Ожидаем второго игрока.", show_alert=True)
            return

        if uid in game["choices"]:
            await call.answer("Ты уже сделал выбор!", show_alert=True)
            return

        if choice not in ("rock", "paper", "scissors"):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        game["choices"][uid] = choice
        await call.answer("Выбор принят!")

        if len(game["choices"]) < 2:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                "Первый игрок сделал выбор.\n"
                "Ожидаем второго!",
                rps_keyboard(gid)
            )
            return

        p1, p2 = game["players"]
        c1 = game["choices"][p1]
        c2 = game["choices"][p2]

        names = {
            "rock": "🪨 Камень",
            "paper": "📄 Бумага",
            "scissors": "✂️ Ножницы",
        }

        if c1 == c2:
            result = "🤝 Ничья!"
        elif (c1, c2) in (
            ("rock", "scissors"),
            ("paper", "rock"),
            ("scissors", "paper"),
        ):
            result = f"🏆 Победил {game['names'][p1]}!"
        else:
            result = f"🏆 Победил {game['names'][p2]}!"

        await safe_edit(
            call,
            "✊ Результат игры!\n\n"
            f"{game['names'][p1]}: {names[c1]}\n"
            f"{game['names'][p2]}: {names[c2]}\n\n"
            f"{result}"
        )

        games.pop(gid, None)


# =============== TIC TAC TOE ===============

@dp.callback_query(F.data.startswith("t:"))
async def ttt_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "ttt":
        await call.answer("Игра уже недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    if action == "join":
        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 2:
            await safe_edit(
                call,
                "⭕ Крестики-нолики!\n\n"
                f"❌ {game['names'][game['players'][0]]}\n"
                f"⭕ {game['names'][game['players'][1]]}\n\n"
                "Первый ход — крестики.",
                ttt_keyboard(gid, game["board"])
            )

        return

    if action == "move":
        if len(game["players"]) < 2:
            await call.answer("Ожидаем второго игрока.", show_alert=True)
            return

        if uid not in game["players"]:
            await call.answer("Ты не участвуешь в игре.", show_alert=True)
            return

        try:
            index = int(extra[0])
        except (ValueError, IndexError):
            await call.answer("Неверный ход.", show_alert=True)
            return

        if not 0 <= index < 9:
            await call.answer("Неверная клетка.", show_alert=True)
            return

        if game["board"][index]:
            await call.answer("Клетка занята!", show_alert=True)
            return

        expected = game["players"][0 if game["turn"] == "X" else 1]

        if uid != expected:
            await call.answer("Сейчас не твой ход!", show_alert=True)
            return

        game["board"][index] = game["turn"]
        board = game["board"]

        wins = [
            (0, 1, 2), (3, 4, 5), (6, 7, 8),
            (0, 3, 6), (1, 4, 7), (2, 5, 8),
            (0, 4, 8), (2, 4, 6),
        ]

        winner = None

        for a, b, c in wins:
            if board[a] and board[a] == board[b] == board[c]:
                winner = board[a]
                break

        if winner:
            winner_id = game["players"][0 if winner == "X" else 1]

            await call.answer("Победа!")

            await safe_edit(
                call,
                f"🏆 Победил {game['names'][winner_id]} ({winner})!",
                ttt_keyboard(gid, board)
            )

            games.pop(gid, None)
            return

        if all(board):
            await call.answer("Ничья!")

            await safe_edit(
                call,
                "🤝 Ничья!",
                ttt_keyboard(gid, board)
            )

            games.pop(gid, None)
            return

        game["turn"] = "O" if game["turn"] == "X" else "X"

        await call.answer("Ход сделан!")

        await safe_edit(
            call,
            "⭕ Крестики-нолики!\n\n"
            f"❌ {game['names'][game['players'][0]]}\n"
            f"⭕ {game['names'][game['players'][1]]}\n\n"
            f"Сейчас ход: {game['turn']}",
            ttt_keyboard(gid, board)
        )


# =============== DICE ===============

@dp.callback_query(F.data.startswith("d:"))
async def dice_callback(call: CallbackQuery):
    _, action, gid = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "dice":
        await call.answer("Игра уже недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    if uid not in game["players"]:
        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

    if uid in game["rolled"]:
        await call.answer("Ты уже бросил кубик!")
        return

    game["rolled"][uid] = random.randint(1, 6)

    await call.answer("🎲 Кубик брошен!")

    if len(game["rolled"]) < 2:
        await safe_edit(
            call,
            f"🎲 {game['names'][uid]} бросил кубик!\n"
            "Ожидаем второго игрока...",
            join_keyboard("d", gid, "🎲 Присоединиться и бросить")
        )
        return

    p1, p2 = game["players"]
    n1 = game["rolled"][p1]
    n2 = game["rolled"][p2]

    if n1 > n2:
        result = f"🏆 Победил {game['names'][p1]}!"
    elif n2 > n1:
        result = f"🏆 Победил {game['names'][p2]}!"
    else:
        result = "🤝 Ничья!"

    await safe_edit(
        call,
        "🎲 Результат!\n\n"
        f"{game['names'][p1]}: 🎲 {n1}\n"
        f"{game['names'][p2]}: 🎲 {n2}\n\n"
        f"{result}"
    )

    games.pop(gid, None)


# =============== COIN ===============

@dp.callback_query(F.data.startswith("c:"))
async def coin_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "coin":
        await call.answer("Игра уже недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    if action == "join":
        if uid in game["players"]:
            await call.answer("Ты уже присоединился!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 2:
            await safe_edit(
                call,
                "🪙 Орёл или решка!\n\n"
                f"Первый игрок: {game['names'][game['players'][0]]}\n"
                f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
                "Первый игрок выбирает сторону.",
                coin_keyboard(gid)
            )

        return

    if action == "pick":
        if len(game["players"]) < 2:
            await call.answer("Ожидаем второго игрока.", show_alert=True)
            return

        if uid != game["players"][0]:
            await call.answer("Выбирает первый игрок!", show_alert=True)
            return

        if game["choice"] is not None:
            await call.answer("Сторона уже выбрана!", show_alert=True)
            return

        chosen = extra[0]

        if chosen not in ("heads", "tails"):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        game["choice"] = chosen

        await call.answer("Монетка подбрасывается!")

        await safe_edit(call, "🪙 Монетка подбрасывается...")
        await asyncio.sleep(1)

        result = random.choice(["heads", "tails"])

        result_text = "🦅 Орёл" if result == "heads" else "🌑 Решка"

        if result == chosen:
            outcome = f"🏆 Угадал {game['names'][uid]}!"
        else:
            outcome = "😅 В этот раз не угадал!"

        await safe_edit(
            call,
            "🪙 Монетка остановилась!\n\n"
            f"Выпало: {result_text}\n\n"
            f"{outcome}"
        )

        games.pop(gid, None)


# =============== GUESS ANIMAL ===============

@dp.callback_query(F.data.startswith("a:"))
async def animal_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "animal":
        await call.answer("Игра уже недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    if action == "join":
        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "🐾 Угадай животное!\n\n"
                "Первый игрок, загадай животное:",
                animal_keyboard(gid, game["animals"], "secret")
            )

        else:
            if game["secret"] is None:
                await safe_edit(
                    call,
                    "🐾 Второй игрок присоединился!\n"
                    "Ожидаем, пока первый загадает животное..."
                )
            else:
                await safe_edit(
                    call,
                    "🐾 Животное загадано!\n\n"
                    "Второй игрок, попробуй угадать:",
                    animal_keyboard(gid, game["animals"], "guess")
                )

        return

    if action == "secret":
        if not game["players"] or uid != game["players"][0]:
            await call.answer("Загадывает первый игрок!", show_alert=True)
            return

        if game["secret"] is not None:
            await call.answer("Животное уже загадано!")
            return

        try:
            index = int(extra[0])
            secret = game["animals"][index]
        except (ValueError, IndexError):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        game["secret"] = secret

        await call.answer("Животное загадано!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "🐾 Животное загадано!\n\n"
                "Теперь отправь игру второму игроку, чтобы он присоединился.",
                join_keyboard("a", gid, "🐾 Присоединиться")
            )
        else:
            await safe_edit(
                call,
                "🐾 Животное загадано!\n\n"
                "Второй игрок, попробуй угадать:",
                animal_keyboard(gid, game["animals"], "guess")
            )

        return

    if action == "guess":
        if len(game["players"]) < 2 or uid != game["players"][1]:
            await call.answer("Угадывать может второй игрок!", show_alert=True)
            return

        if game["secret"] is None:
            await call.answer("Животное ещё не загадано.", show_alert=True)
            return

        try:
            index = int(extra[0])
            chosen = game["animals"][index]
        except (ValueError, IndexError):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        secret = game["secret"]

        if chosen == secret:
            result = "🎉 Правильно! Ты угадал!"
        else:
            result = f"❌ Не угадал! Было загадано: {secret}"

        await call.answer("Ответ принят!")

        await safe_edit(
            call,
            "🐾 Результат игры!\n\n"
            f"Твой выбор: {chosen}\n"
            f"{result}"
        )

        games.pop(gid, None)


# =============== BOX ===============

@dp.callback_query(F.data.startswith("b:open:"))
async def open_box(call: CallbackQuery):
    gid = call.data.split(":")[2]
    box = get_box(gid)

    if not box:
        await call.answer(
            "⌛ Срок действия коробки истёк или она недоступна.",
            show_alert=True
        )
        return

    if box["private"]:
        username = (call.from_user.username or "").lower()

        if username != box["target"]:
            await call.answer(
                "⛔ Вам нельзя это смотреть!",
                show_alert=True
            )
            return

        remaining = format_remaining(box["expires"])

        await call.answer(
            f"📦 Секрет:\n\n{box['secret']}\n\n"
            f"⏳ Осталось: {remaining}",
            show_alert=True
        )
        return

    remaining = format_remaining(box["expires"])

    await call.answer(
        f"📦 Сюрприз:\n\n{box['secret']}\n\n"
        f"⏳ Осталось: {remaining}",
        show_alert=True
    )

    delete_box(gid)


# =============== START ===============

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🎮 UGRAX Games\n\n"
        "Чтобы открыть список игр, напиши в любом чате:\n"
        "@UGRAXGamesBot\n\n"
        "📦 Личная коробка:\n"
        "@UGRAXGamesBot бокс @username секрет\n\n"
        "📦 Обычная коробка:\n"
        "@UGRAXGamesBot коробка секрет\n\n"
        "⏳ Коробки действуют 3 часа."
    )


# =============== WEBHOOK ===============

async def health(request):
    return web.Response(text="UGRAX Games is running!")


async def on_startup(app):
    init_database()

    await bot.set_webhook(
        url=f"{BASE_URL.rstrip('/')}{WEBHOOK_PATH}",
        secret_token=SECRET,
        allowed_updates=dp.resolve_used_update_types(),
    )

    print("UGRAX Games started!")


async def on_shutdown(app):
    await bot.delete_webhook()
    await bot.session.close()


# =============== APP ===============

async def main():
    app = web.Application()

    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=SECRET,
    )

    handler.register(app, path=WEBHOOK_PATH)

    setup_application(app, dp, bot=bot)

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    port = int(os.getenv("PORT", 10000))

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(
        runner,
        host="0.0.0.0",
        port=port,
    )

    await site.start()

    print(f"Server started on port {port}")

    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
