import os
import asyncio
import random
import secrets
import uuid
import time
import sqlite3
import json
from pathlib import Path

from aiohttp import web
from games_web import setup_games_web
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
from aiogram.filters import Command, CommandStart
from aiogram.exceptions import TelegramBadRequest
from aiogram.webhook.aiohttp_server import (
    SimpleRequestHandler,
    setup_application,
)


# ============================================================
# SETTINGS
# ============================================================

TOKEN = os.getenv("BOT_TOKEN")
BASE_URL = os.getenv("WEBHOOK_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL")
SECRET = os.getenv("WEBHOOK_SECRET")

WEBHOOK_PATH = "/telegram-webhook"
GAME_TTL = 3 * 60 * 60
DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not BASE_URL:
    raise RuntimeError("WEBHOOK_BASE_URL is missing")

if not SECRET:
    raise RuntimeError("WEBHOOK_SECRET is missing")

bot = Bot(token=TOKEN)
dp = Dispatcher()

from daily_prediction import register_daily_prediction
register_daily_prediction(dp)

from daily_joke import register_daily_joke
register_daily_joke(dp)

from podkat import get_inline_results, register_podkat
register_podkat(dp)

from detective import register_detective, handle_detective_start
register_detective(dp, bot)

games = {}
game_locks = {}
heart_tasks = {}
cleanup_task = None
webhook_task = None


# ============================================================
# LOCKS
# ============================================================

def get_game_lock(gid):
    if gid not in game_locks:
        game_locks[gid] = asyncio.Lock()
    return game_locks[gid]


def cleanup_game_lock(gid):
    lock = game_locks.get(gid)
    if lock and not lock.locked():
        game_locks.pop(gid, None)


def parse_callback(data, expected_prefix=None):
    if not isinstance(data, str):
        return None

    parts = data.split(":")

    if len(parts) < 3:
        return None

    if expected_prefix and parts[0] != expected_prefix:
        return None

    if not parts[2]:
        return None

    return parts


# ============================================================
# DATABASE
# ============================================================

def db_connect():
    return sqlite3.connect(DB_PATH, timeout=30)


def init_database():
    Path(DB_PATH).parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with db_connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created REAL NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS boxes (
                id TEXT PRIMARY KEY,
                secret TEXT NOT NULL,
                target TEXT,
                private INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL,
                expires REAL NOT NULL
            )
        """)

        columns = [
            row[1]
            for row in db.execute(
                "PRAGMA table_info(boxes)"
            ).fetchall()
        ]

        if "private" not in columns:
            db.execute("""
                ALTER TABLE boxes
                ADD COLUMN private INTEGER NOT NULL DEFAULT 0
            """)

        db.commit()

    load_games()
    cleanup_expired()

    print("Database initialized")


def normalize_game(game):
    for field in (
        "names",
        "choices",
        "rolled",
        "coin_choices",
    ):
        if isinstance(game.get(field), dict):
            converted = {}

            for key, value in game[field].items():
                try:
                    converted[int(key)] = value
                except (ValueError, TypeError):
                    continue

            game[field] = converted

    game.setdefault("players", [])
    game.setdefault("names", {})

    if game.get("type") == "dice":
        game.setdefault("rolled", {})

    if game.get("type") == "coin":
        game.setdefault("coin_choices", {})
        game.setdefault("resolving", False)
        game.setdefault("mode", "multi")

    if game.get("type") == "animal":
        game.setdefault("finished", False)
        game.setdefault("secret", None)
        game.setdefault("last_answer", None)
        game.setdefault(
            "remaining",
            list(range(len(game.get("animals", [])))),
        )

    if game.get("type") == "ttt":
        board = game.get("board", [])

        if not isinstance(board, list) or len(board) != 9:
            game["board"] = [""] * 9

        game.setdefault("turn", "X")

    return game


def save_game(gid):
    game = games.get(gid)

    if not game:
        return

    data = json.dumps(
        game,
        ensure_ascii=False,
    )

    with db_connect() as db:
        db.execute(
            """
            INSERT OR REPLACE INTO games
            (id, data, created)
            VALUES (?, ?, ?)
            """,
            (
                gid,
                data,
                game["created"],
            ),
        )
        db.commit()


def load_games():
    now = time.time()

    with db_connect() as db:
        rows = db.execute(
            "SELECT id, data, created FROM games"
        ).fetchall()

        db.execute(
            "DELETE FROM games WHERE created < ?",
            (now - GAME_TTL,),
        )

        db.commit()

    for gid, raw_data, created in rows:
        if now - created >= GAME_TTL:
            continue

        try:
            games[gid] = normalize_game(
                json.loads(raw_data)
            )
        except Exception as error:
            print(f"Game loading error: {error}")

    print(f"Loaded games: {len(games)}")


def cleanup_expired():
    now = time.time()

    expired = [
        gid
        for gid, game in list(games.items())
        if now - game.get("created", 0) >= GAME_TTL
    ]

    for gid in expired:
        games.pop(gid, None)
        cleanup_game_lock(gid)

    with db_connect() as db:
        db.execute(
            "DELETE FROM games WHERE created < ?",
            (now - GAME_TTL,),
        )

        db.execute(
            "DELETE FROM boxes WHERE expires <= ?",
            (now,),
        )

        db.commit()


def get_game(gid):
    game = games.get(gid)

    if game is None:
        try:
            with db_connect() as db:
                row = db.execute(
                    "SELECT data, created FROM games WHERE id = ?",
                    (gid,),
                ).fetchone()

            if not row:
                return None

            raw_data, created = row

            if time.time() - created >= GAME_TTL:
                remove_game(gid)
                return None

            game = normalize_game(json.loads(raw_data))
            games[gid] = game

        except Exception as error:
            print(f"Game recovery error: {error}")
            return None

    if time.time() - game.get("created", 0) >= GAME_TTL:
        remove_game(gid)
        return None

    return game


def create_game(game_type, **extra):
    gid = uuid.uuid4().hex[:8]

    games[gid] = {
        "type": game_type,
        "created": time.time(),
        "players": [],
        "names": {},
        **extra,
    }

    save_game(gid)
    return gid


def remove_game(gid):
    games.pop(gid, None)

    with db_connect() as db:
        db.execute(
            "DELETE FROM games WHERE id = ?",
            (gid,),
        )
        db.commit()

    cleanup_game_lock(gid)


# ============================================================
# BOXES
# ============================================================

def new_id():
    return uuid.uuid4().hex[:8]


def create_box(gid, secret_text, target=None):
    now = time.time()

    with db_connect() as db:
        db.execute(
            """
            INSERT OR REPLACE INTO boxes
            (id, secret, target, private, created, expires)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                gid,
                secret_text,
                target,
                1 if target else 0,
                now,
                now + GAME_TTL,
            ),
        )
        db.commit()


def get_box(gid):
    now = time.time()

    with db_connect() as db:
        row = db.execute(
            """
            SELECT id, secret, target, private, created, expires
            FROM boxes
            WHERE id = ?
            """,
            (gid,),
        ).fetchone()

        if not row:
            return None

        if now >= row[5]:
            db.execute(
                "DELETE FROM boxes WHERE id = ?",
                (gid,),
            )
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
        db.execute(
            "DELETE FROM boxes WHERE id = ?",
            (gid,),
        )
        db.commit()


def format_remaining(expires):
    seconds = max(
        0,
        int(expires - time.time()),
    )

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours} ч. {minutes} мин."

    if minutes:
        return f"{minutes} мин. {seconds} сек."

    return f"{seconds} сек."


# ============================================================
# HELPERS
# ============================================================

def player_name(user):
    return user.full_name or user.username or "Игрок"


def make_article(
    gid,
    title,
    description,
    text,
    keyboard=None,
):
    return InlineQueryResultArticle(
        id=gid,
        title=title,
        description=description,
        input_message_content=InputTextMessageContent(
            message_text=text,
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

    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            print(f"Edit error: {error}")

    except Exception as error:
        print(f"Unexpected edit error: {error}")


def join_keyboard(prefix, gid, label="🎮 Присоединиться"):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text=label,
                callback_data=f"{prefix}:join:{gid}",
            )
        ]]
    )


# ============================================================
# HEART
# ============================================================

def heart_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="❤️ Запустить сердечко",
                callback_data="heart:start",
            )
        ]]
    )


async def animate_heart(inline_message_id):
    frames = ["💓", "❤️", "💗", "❤️"]
    task = asyncio.current_task()

    try:
        for _ in range(3):
            for emoji in frames:
                await asyncio.sleep(1)

                await bot.edit_message_text(
                    inline_message_id=inline_message_id,
                    text=emoji,
                    reply_markup=heart_keyboard(),
                )

    except TelegramBadRequest as error:
        print(f"Heart animation stopped: {error}")

    except asyncio.CancelledError:
        raise

    except Exception as error:
        print(f"Heart animation error: {error}")

    finally:
        if heart_tasks.get(inline_message_id) is task:
            heart_tasks.pop(inline_message_id, None)


@dp.callback_query(F.data == "heart:start")
async def heart_start(call: CallbackQuery):
    if not call.inline_message_id:
        await call.answer(
            "Не удалось получить сообщение.",
            show_alert=True,
        )
        return

    old_task = heart_tasks.get(call.inline_message_id)

    if old_task and not old_task.done():
        await call.answer("❤️ Сердечко уже работает!")
        return

    task = asyncio.create_task(
        animate_heart(call.inline_message_id)
    )

    heart_tasks[call.inline_message_id] = task

    await call.answer("❤️ Запущено!")


# ============================================================
# KEYBOARDS
# ============================================================

def rps_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🪨 Камень",
                callback_data=f"r:pick:{gid}:rock",
            ),
            InlineKeyboardButton(
                text="📄 Бумага",
                callback_data=f"r:pick:{gid}:paper",
            ),
            InlineKeyboardButton(
                text="✂️ Ножницы",
                callback_data=f"r:pick:{gid}:scissors",
            ),
        ]]
    )


def ttt_keyboard(gid, board, winning_line=None):
    winning_line = winning_line or []
    buttons = []

    for i, value in enumerate(board):
        label = (
            f"🔴{value}"
            if i in winning_line
            else (value or "▫️")
        )

        buttons.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"t:move:{gid}:{i}",
            )
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            buttons[0:3],
            buttons[3:6],
            buttons[6:9],
        ]
    )



# ------------------------------------------------------------
# TIC TAC TOE STATE RECOVERY
# ------------------------------------------------------------

_TTT_BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_TTT_WIN_LINES = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
)


def _ttt_to_base36(number):
    number = int(number)
    if number == 0:
        return "0"

    result = ""
    while number:
        number, remainder = divmod(number, 36)
        result = _TTT_BASE36[remainder] + result

    return result


def _ttt_from_base36(value):
    if not value or len(value) > 13:
        raise ValueError("Invalid base36 value")
    return int(value, 36)


def _ttt_encode_board(board):
    if not isinstance(board, list) or len(board) != 9:
        raise ValueError("Invalid tic-tac-toe board")

    values = {"": 0, "X": 1, "O": 2}
    encoded = 0
    multiplier = 1

    for cell in board:
        if cell not in values:
            raise ValueError("Invalid tic-tac-toe cell")
        encoded += values[cell] * multiplier
        multiplier *= 3

    return _ttt_to_base36(encoded)


def _ttt_decode_board(value):
    if not value or len(value) > 3:
        return None

    try:
        encoded = int(value, 36)
    except ValueError:
        return None

    if not 0 <= encoded < 3 ** 9:
        return None

    values = ("", "X", "O")
    board = []

    for _ in range(9):
        encoded, cell = divmod(encoded, 3)
        board.append(values[cell])

    return board


def ttt_find_winner(board):
    for line in _TTT_WIN_LINES:
        a, b, c = line

        if (
            board[a]
            and board[a] == board[b] == board[c]
        ):
            return board[a], line

    return None, None


def ttt_join_keyboard_v2(gid, created, first_player=None):
    if first_player is None:
        callback_data = f"t2:join:{gid}:{int(created)}"
    else:
        callback_data = (
            f"t2:join:{gid}:{int(created)}:"
            f"{_ttt_to_base36(first_player)}"
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🎮 Присоединиться",
                callback_data=callback_data,
            )
        ]]
    )


def ttt_keyboard_v2(gid, game):
    players = game["players"]
    p1, p2 = int(players[0]), int(players[1])
    created = int(game["created"])
    board_code = _ttt_encode_board(game["board"])
    buttons = []

    for index, value in enumerate(game["board"]):
        buttons.append(
            InlineKeyboardButton(
                text=value or "▫️",
                callback_data=(
                    f"t2:move:{gid}:"
                    f"{_ttt_to_base36(p1)}:"
                    f"{_ttt_to_base36(p2)}:"
                    f"{created}:{board_code}:{index}"
                ),
            )
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            buttons[0:3],
            buttons[3:6],
            buttons[6:9],
        ]
    )


def _ttt_recovered_game(created, players, board):
    names = {}

    if players:
        names[int(players[0])] = "Игрок 1"
    if len(players) > 1:
        names[int(players[1])] = "Игрок 2"

    x_count = board.count("X")
    o_count = board.count("O")

    return {
        "type": "ttt",
        "created": float(created),
        "players": [int(player) for player in players],
        "names": names,
        "board": list(board),
        "turn": "X" if x_count == o_count else "O",
    }


def coin_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🪙 Орёл",
                callback_data=f"c:pick:{gid}:heads",
            ),
            InlineKeyboardButton(
                text="⚫ Решка",
                callback_data=f"c:pick:{gid}:tails",
            ),
        ]]
    )


def coin_join_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎮 Присоединиться",
                    callback_data=f"c:join:{gid}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="👤 Начать одному",
                    callback_data=f"c:single:{gid}",
                )
            ],
        ]
    )


# ============================================================
# ANIMALS
# ============================================================

ANIMAL_POOL = [
    "🐶 Собака", "🐱 Кошка", "🐻 Медведь", "🦊 Лиса",
    "🐺 Волк", "🐰 Кролик", "🦁 Лев", "🐯 Тигр",
    "🐸 Лягушка", "🐵 Обезьяна", "🐼 Панда", "🐨 Коала",
    "🐮 Корова", "🐷 Свинья", "🐴 Лошадь", "🐘 Слон",
    "🦒 Жираф", "🦓 Зебра", "🐧 Пингвин", "🐬 Дельфин",
    "🦈 Акула", "🐊 Крокодил", "🐢 Черепаха", "🐍 Змея",
    "🦅 Орёл", "🦉 Сова", "🦜 Попугай", "🦚 Павлин",
    "🦩 Фламинго", "🦢 Лебедь", "🦆 Утка", "🐔 Курица",
    "🐓 Петух", "🦃 Индейка", "🦇 Летучая мышь",
    "🐿️ Белка", "🦔 Ёж", "🦝 Енот", "🦡 Барсук",
    "🦨 Скунс", "🦦 Выдра", "🦥 Ленивец", "🦘 Кенгуру",
    "🐪 Верблюд", "🦏 Носорог", "🦛 Бегемот", "🐃 Буйвол",
    "🐂 Бык", "🐑 Овца", "🐐 Коза", "🦌 Олень",
    "🫎 Лось", "🐗 Кабан", "🐀 Крыса", "🐁 Мышь",
    "🐹 Хомяк", "🦫 Бобр", "🦙 Лама", "🦣 Мамонт",
    "🐆 Леопард", "🐅 Ягуар", "🦍 Горилла",
    "🦧 Орангутан", "🐒 Мартышка", "🐜 Муравей",
    "🐝 Пчела", "🦋 Бабочка", "🐌 Улитка", "🪲 Жук",
    "🦂 Скорпион", "🕷️ Паук", "🐙 Осьминог",
    "🦑 Кальмар", "🦀 Краб", "🦞 Лобстер",
    "🦐 Креветка", "🐠 Рыба", "🐡 Рыба-шар",
    "🐳 Кит", "🐋 Синий кит", "🦭 Тюлень",
    "🦎 Ящерица", "🦖 Динозавр",
    "🦕 Длинношеий динозавр", "🦤 Дронт",
    "🐦 Воробей", "🐦‍⬛ Ворон", "🦬 Зубр",
    "🐏 Баран", "🐎 Мустанг", "🦔 Дикобраз",
    "🐦 Журавль", "🐦 Аист", "🦉 Филин",
    "🐩 Пудель", "🐈‍⬛ Чёрная кошка",
    "🦌 Северный олень", "🐕 Дикая собака",
    "🦮 Собака-поводырь", "🐦 Тукан",
    "🦚 Фазан", "🦇 Крылан", "🐊 Аллигатор",
    "🐍 Питон", "🦎 Хамелеон", "🐟 Лосось",
    "🐟 Форель", "🐠 Рыба-клоун",
    "🐬 Морская свинья", "🦜 Какаду",
    "🐦 Синица", "🐦 Голубь", "🦅 Сокол",
    "🦅 Ястреб", "🦢 Гусь", "🐐 Горный козёл",
    "🦌 Косуля", "🐾 Росомаха", "🦦 Морская выдра",
    "🐿️ Бурундук", "🐀 Песчанка",
    "🐹 Морская свинка", "🐒 Шимпанзе",
    "🐜 Термит", "🪰 Муха", "🦟 Комар",
    "🪳 Таракан", "🦗 Сверчок", "🐛 Гусеница",
    "🐞 Божья коровка", "🪱 Червь", "🪼 Медуза",
    "🪸 Коралловый полип", "🐚 Морская раковина",
    "🐌 Морской слизень",
]

ANIMAL_COUNT = 20


def create_animal_game():
    selected = random.sample(
        ANIMAL_POOL,
        ANIMAL_COUNT,
    )

    return create_game(
        "animal",
        secret=None,
        animals=selected,
        remaining=list(range(ANIMAL_COUNT)),
        finished=False,
        last_answer=None,
    )


def animal_secret_keyboard(gid, animals):
    rows = []

    for i in range(0, len(animals), 4):
        rows.append([
            InlineKeyboardButton(
                text=animals[index],
                callback_data=f"a:secret:{gid}:{index}",
            )
            for index in range(
                i,
                min(i + 4, len(animals)),
            )
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def animal_play_keyboard(gid, animals, remaining):
    rows = []

    for i in range(0, len(animals), 4):
        row = []

        for index in range(
            i,
            min(i + 4, len(animals)),
        ):
            if index in remaining:
                label = animals[index]
            else:
                label = "❌"

            row.append(
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"a:remove:{gid}:{index}",
                )
            )

        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


def animal_answer_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="✅ Да",
                callback_data=f"a:answer:{gid}:yes",
            ),
            InlineKeyboardButton(
                text="❌ Нет",
                callback_data=f"a:answer:{gid}:no",
            ),
        ]]
    )


def animal_game_keyboard(gid, animals, remaining):
    rows = [[
        InlineKeyboardButton(
            text="✅ Да",
            callback_data=f"a:answer:{gid}:yes",
        ),
        InlineKeyboardButton(
            text="❌ Нет",
            callback_data=f"a:answer:{gid}:no",
        ),
    ]]

    for i in range(0, len(animals), 4):
        row = []

        for index in range(
            i,
            min(i + 4, len(animals)),
        ):
            label = (
                animals[index]
                if index in remaining
                else "❌"
            )

            row.append(
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"a:remove:{gid}:{index}",
                )
            )

        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


# ============================================================
# MAGIC BALL
# ============================================================

MAGIC_BALL_ANSWERS = (
    "Да",
    "Нет",
    "Может быть",
    "Скорее да",
    "Скорее нет",
    "Определённо да",
    "Определённо нет",
    "Не сегодня",
    "Спроси позже",
    "Пока неизвестно",
    "Шансы высоки",
    "Шансы малы",
    "Всё указывает на «да»",
    "Знаки говорят «нет»",
    "Не рассчитывай на это",
    "Время покажет",
    "Ответ скрыт",
    "Никогда",
    "Очень вероятно",
    "Маловероятно",
    "Без сомнений — да",
    "Лучше не надо",
    "Есть такая вероятность",
    "Пока рано говорить",
    "Вселенная за тебя",
    "Сегодня удача на твоей стороне",
    "Не похоже на правду",
    "Всё может измениться",
    "Ответ положительный",
    "Ответ отрицательный",
    "Попробуй ещё раз позже",
    "Скоро узнаешь",
    "Вероятность почти нулевая",
    "Вероятность очень высокая",
    "Да, но не сразу",
    "Нет, и это окончательно",
    "Звёзды пока молчат",
    "Похоже, что да",
    "Похоже, что нет",
    "Точно сказать нельзя",
)


def magic_ball_random_answer():
    # Выбор полностью независим от текста вопроса и его длины.
    # secrets.randbelow использует системный криптографический генератор.
    return MAGIC_BALL_ANSWERS[secrets.randbelow(len(MAGIC_BALL_ANSWERS))]


def magic_ball_keyboard(gid):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🔮 Получить ответ",
                callback_data=f"mb:answer:{gid}",
            )
        ]]
    )


# ============================================================
# INLINE MENU
# ============================================================

@dp.inline_query()
async def inline_games(query: InlineQuery):
    search = query.query.strip().lower()

    # Магический шар должен обрабатываться раньше универсальных действий,
    # иначе запросы вида «шар в тебе есть кто-то?» перехватываются podkat.py.
    is_magic_ball_query = (
        search in ("шар", "магический шар", "шарик")
        or search.startswith("шар ")
        or search.startswith("магический шар ")
        or search.startswith("шарик ")
    )
    if not is_magic_ball_query:
        action_results = await get_inline_results(query)
        if action_results is not None:
            await query.answer(action_results, cache_time=0, is_personal=True)
            return

    results = []

    if search == "ударить" or search.startswith("ударить "):
        parts = query.query.strip().split(maxsplit=1)
        if len(parts) != 2:
            results.append(make_article(
                "hit_help",
                "🥊 Игровое действие",
                "Укажи пользователя по username",
                "Чтобы создать карточку, напиши:\n"
                "@UGRAXGamesBot ударить @username\n\n"
                "Это только шуточное виртуальное действие в чате.",
            ))
        else:
            target = parts[1].strip()
            username = target[1:] if target.startswith("@") else ""
            if (
                not username
                or len(username) < 5
                or len(username) > 32
                or not all(ch.isalnum() or ch == "_" for ch in username)
            ):
                results.append(make_article(
                    "hit_invalid",
                    "❗ Укажи username",
                    "Формат: ударить @username",
                    "Пример:\n@UGRAXGamesBot ударить @username",
                ))
            else:
                gid = create_game(
                    "playful_hit",
                    target=username.lower(),
                    creator_id=query.from_user.id,
                    creator_name=query.from_user.full_name or query.from_user.username or "Игрок",
                    confirmed=False,
                )
                results.append(make_article(
                    f"hit_{gid}",
                    "🥊 Подтвердить игровое действие",
                    f"Цель: @{username}",
                    f"🥊 Игровое действие для @{username}\n\n"
                    "Это шуточная виртуальная карточка, не реальное действие. "
                    "Подтвердить?",
                    InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="Да",
                            callback_data=f"hit:yes:{gid}",
                        ),
                        InlineKeyboardButton(
                            text="Нет",
                            callback_data=f"hit:no:{gid}",
                        ),
                    ]]),
                ))

    elif search in ("детектив", "расследование"):
        results.append(make_article(
            "detective_help",
            "🕵️ Совместное расследование",
            "Раскройте дело вдвоём в личных сообщениях",
            "🕵️ Детектив UGRAX Games\n\n"
            "Чтобы начать новое расследование, открой личный чат с ботом и напиши /detective.\n"
            "Пригласи напарника по ссылке — вы будете раскрывать дело вместе.",
        ))

    elif search in ("сердечко", "сердце", "heart"):
        results.append(make_article(
            "heart_animation",
            "❤️ Бьющееся сердечко",
            "Запусти анимацию",
            "❤️",
            heart_keyboard(),
        ))

    elif search == "бокс":
        results.append(make_article(
            "box_help",
            "🔒 Личная коробка",
            "Только для конкретного пользователя",
            "@UGRAXGamesBot бокс @username секрет",
        ))

    elif search == "коробка":
        results.append(make_article(
            "box_public_help",
            "📦 Обычная коробка",
            "Доступна всем",
            "@UGRAXGamesBot коробка секрет",
        ))

    elif search.startswith("коробка "):
        parts = query.query.strip().split(maxsplit=1)

        if len(parts) < 2 or not parts[1].strip():
            results.append(make_article(
                "box_error",
                "❗ Не хватает текста",
                "Добавь секрет",
                "Пример: @UGRAXGamesBot коробка Привет!",
            ))
        else:
            secret_text = parts[1][:120]
            gid = new_id()
            create_box(gid, secret_text)

            results.append(make_article(
                f"box_{gid}",
                "📦 Обычная коробка",
                "Открыть смогут все",
                "📦 Тебе отправили коробку!\n\n"
                "Нажми кнопку, чтобы открыть секрет.\n"
                "⏳ Коробка действует 3 часа.",
                InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="🔓 Открыть коробку",
                        callback_data=f"b:open:{gid}",
                    )
                ]]),
            ))

    elif search.startswith("бокс "):
        parts = query.query.strip().split(maxsplit=2)

        if (
            len(parts) < 3
            or not parts[1].startswith("@")
            or not parts[2].strip()
        ):
            results.append(make_article(
                "box_error",
                "❗ Неправильный формат",
                "Нужно: бокс @username секрет",
                "Пример:\n@UGRAXGamesBot бокс @username Привет!",
            ))
        else:
            target = parts[1][1:].lower()
            secret_text = parts[2][:120]
            gid = new_id()

            create_box(
                gid,
                secret_text,
                target,
            )

            results.append(make_article(
                f"box_{gid}",
                "🔒 Личная коробка",
                f"Открыть сможет только @{target}",
                "🔒 Тебе отправили личную коробку!\n\n"
                "Нажми кнопку, чтобы открыть её.\n"
                "⏳ Коробка действует 3 часа.",
                InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="🔓 Открыть коробку",
                        callback_data=f"b:open:{gid}",
                    )
                ]]),
            ))

    elif search in ("кубик", "кубики", "dice"):
        gid = create_game(
            "dice",
            rolled={},
        )

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Бросок кубика",
            "Кто выбросит больше?",
            "🎲 Два игрока бросают кубик от 1 до 12.\n"
            "У кого число больше — тот победил!",
            join_keyboard("d", gid, "🎲 Играть"),
        ))

    elif search in (
        "орел", "орёл", "решка",
        "монетка", "монета",
    ):
        gid = create_game(
            "coin",
            coin_choices={},
            resolving=False,
            mode="multi",
        )

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Можно играть вдвоём или одному",
            "🪙 Выбирай сторону монетки!\n\n"
            "Можно присоединиться к другому игроку "
            "или начать одному.",
            coin_join_keyboard(gid),
        ))

    elif search in (
        "животное",
        "животные",
        "угадай животное",
    ):
        gid = create_animal_game()

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Первый загадывает, второй угадывает",
            "🐾 Угадай животное!\n\n"
            "Первый игрок тайно выбирает животное.\n"
            "Второй задаёт вопросы и убирает неподходящие варианты.\n\n"
            "Если нажать на загаданное животное — проигрыш!",
            join_keyboard("a", gid, "🐾 Играть"),
        ))

    elif search in ("шар", "магический шар", "шарик"):
        results.append(make_article(
            "magic_ball_help",
            "🔮 Магический шар",
            "Задай вопрос и получи случайный ответ",
            "🔮 Чтобы задать вопрос, напиши:\n"
            "@UGRAXGamesBot шар твой вопрос\n\n"
            "После отправки нажми кнопку «Получить ответ».",
        ))

    elif search.startswith("шар "):
        question = query.query.strip()[len("шар "):].strip()

        if not question:
            results.append(make_article(
                "magic_ball_empty",
                "🔮 Напиши вопрос",
                "Добавь вопрос после слова «шар»",
                "Пример:\n@UGRAXGamesBot шар я сегодня выиграю?",
            ))
        else:
            gid = create_game(
                "magic_ball",
                question=question[:300],
                answered=False,
            )
            results.append(make_article(
                f"magic_ball_{gid}",
                "🔮 Магический шар",
                f"Вопрос: {question[:100]} — нажми, чтобы получить ответ",
                "🔮 Вопрос отправлен!\n\n"
                f"❓ {question[:300]}\n\n"
                "Нажми кнопку ниже, чтобы шар ответил.",
                magic_ball_keyboard(gid),
            ))

    elif not search:
        results.append(make_article(
            "detective_menu",
            "🕵️ Детектив — совместное расследование",
            "Начните дело вдвоём в личных сообщениях",
            "🕵️ Чтобы начать расследование, открой личный чат с @UGRAXGamesBot и напиши /detective.\n"
            "Пригласи напарника по ссылке и раскройте дело вместе.",
        ))

        results.append(make_article(
            "daily_prediction_menu",
            "🔮 Предсказание дня",
            "Каждый участник получит личное предсказание",
            "🔮 Предсказание дня!\n\n"
            "Отправь эту карточку в чат. Каждый участник сможет "
            "получить своё личное предсказание — его увидит только он.",
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="🔮 Получить предсказание",
                    callback_data="dp:reveal",
                )
            ]]),
        ))

        results.append(make_article(
            "magic_ball_menu",
            "🔮 Магический шар",
            "Задай вопрос — получи случайный ответ",
            "🔮 Магический шар!\n\n"
            "Напиши в поиске:\n"
            "@UGRAXGamesBot шар твой вопрос\n\n"
            "Отправь карточку и нажми «Получить ответ».",
        ))

        gid = create_game(
            "rps",
            choices={},
        )

        results.append(make_article(
            f"rps_{gid}",
            "✊ Камень, ножницы, бумага",
            "Сразись с другим игроком",
            "✊ Камень, ножницы, бумага!",
            join_keyboard("r", gid, "✊ Играть"),
        ))

        gid = create_game(
            "ttt",
            board=[""] * 9,
            turn="X",
        )

        results.append(make_article(
            f"ttt_{gid}",
            "⭕ Крестики-нолики",
            "Игра для двух игроков",
            "⭕ Крестики-нолики!\n\nСобери три символа в ряд!",
            ttt_join_keyboard_v2(gid, int(games[gid]["created"])),
        ))

        gid = create_animal_game()

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Загадай животное, а соперник попробует угадать",
            "🐾 Угадай животное!\n\n"
            "Первый игрок загадывает животное.\n"
            "Второй задаёт вопросы и убирает неподходящие варианты.",
            join_keyboard("a", gid, "🐾 Играть"),
        ))

        gid = create_game("dice", rolled={})

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Кубик",
            "Кто выбросит больше?",
            "🎲 Бросок кубика от 1 до 12!",
            join_keyboard("d", gid, "🎲 Играть"),
        ))

        gid = create_game(
            "coin",
            coin_choices={},
            resolving=False,
            mode="multi",
        )

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Играй один или вдвоём",
            "🪙 Орёл или решка!",
            coin_join_keyboard(gid),
        ))

        results.append(make_article(
            "box_public_menu",
            "📦 Обычная коробка",
            "Секрет для всех",
            "@UGRAXGamesBot коробка секрет",
        ))

        results.append(make_article(
            "box_private_menu",
            "🔒 Личная коробка",
            "Секрет для одного человека",
            "@UGRAXGamesBot бокс @username секрет",
        ))

        results.append(make_article(
            "heart_menu",
            "❤️ Бьющееся сердечко",
            "Запусти анимацию",
            "❤️",
            heart_keyboard(),
        ))

    await query.answer(
        results,
        cache_time=0,
        is_personal=True,
    )


# ============================================================
# PLAYFUL HIT CALLBACK — CONFIRMATION
# ============================================================

@dp.callback_query(F.data.startswith("hit:"))
async def playful_hit_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "hit")
    if not parts or len(parts) != 3 or parts[1] not in ("yes", "no"):
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]
    game = get_game(gid)
    if not game or game.get("type") != "playful_hit":
        await call.answer("Эта карточка уже устарела.", show_alert=True)
        return

    if call.from_user.id != game.get("creator_id"):
        await call.answer("Подтвердить может только автор карточки.", show_alert=True)
        return

    if game.get("confirmed"):
        await call.answer("Действие уже обработано.", show_alert=True)
        return

    game["confirmed"] = True
    save_game(gid)

    if parts[1] == "no":
        await call.answer("Отменено.")
        await safe_edit(call, "↩️ Игровое действие отменено.", None)
        remove_game(gid)
        return

    target = str(game.get("target", "игрок"))[:32]
    creator = str(game.get("creator_name", "Игрок"))[:64]
    await call.answer("🥊 Готово!")
    await safe_edit(
        call,
        f"🥊 {creator} виртуально ударил @{target}!\n\n"
        "😄 Это только шуточный игровой результат.",
        None,
    )
    remove_game(gid)


# ============================================================
# MAGIC BALL CALLBACK — REVEAL AFTER SENDING
# ============================================================

@dp.callback_query(F.data.startswith("mb:"))
async def magic_ball_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "mb")

    if not parts or parts[1] != "answer":
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        game = get_game(gid)

        if not game or game.get("type") != "magic_ball":
            await call.answer(
                "🔮 Эта карточка уже устарела. Задай новый вопрос.",
                show_alert=True,
            )
            return

        if game.get("answered"):
            await call.answer("Шар уже ответил!", show_alert=True)
            return

        question = str(game.get("question", ""))[:300]
        answer = magic_ball_random_answer()
        game["answered"] = True
        save_game(gid)

        answer_text = (
            "🔮 Магический шар отвечает!\n\n"
            f"❓ {question}\n\n"
            f"✨ {answer}!"
        )

        if call.inline_message_id:
            await call.answer("🔮 Магический шар ответил!")
            await safe_edit(call, answer_text, None)
        else:
            await call.answer(answer_text, show_alert=True)

        remove_game(gid)


# ============================================================
# ROCK PAPER SCISSORS
# ============================================================

@dp.callback_query(F.data.startswith("r:"))
async def rps_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "r")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await rps_callback_locked(call)


async def rps_callback_locked(call):
    parts = parse_callback(call.data, "r")

    if not parts:
        await call.answer("Некорректное действие.")
        return

    _, action, gid, *extra = parts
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
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                f"Игрок 1: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                join_keyboard("r", gid),
            )
        else:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                f"Игрок 1: {game['names'][game['players'][0]]}\n"
                f"Игрок 2: {game['names'][game['players'][1]]}\n\n"
                "Выбирайте ход!",
                rps_keyboard(gid),
            )

        return

    if action != "pick":
        await call.answer("Неизвестное действие.")
        return

    if uid not in game["players"]:
        await call.answer("Ты не участвуешь.", show_alert=True)
        return

    if len(game["players"]) < 2:
        await call.answer("Ожидаем второго игрока.")
        return

    if uid in game["choices"]:
        await call.answer("Ты уже сделал выбор!")
        return

    choice = extra[0] if extra else ""

    if choice not in ("rock", "paper", "scissors"):
        await call.answer("Неверный выбор.", show_alert=True)
        return

    game["choices"][uid] = choice
    save_game(gid)

    await call.answer("Выбор принят!")

    if len(game["choices"]) < 2:
        await safe_edit(
            call,
            f"✊ {game['names'][uid]} уже сделал выбор.\n"
            "Ожидаем второго игрока...",
            rps_keyboard(gid),
        )
        return

    p1, p2 = game["players"]
    c1 = game["choices"][p1]
    c2 = game["choices"][p2]

    labels = {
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
        f"{game['names'][p1]}: {labels[c1]}\n"
        f"{game['names'][p2]}: {labels[c2]}\n\n"
        f"{result}",
    )

    remove_game(gid)


# ============================================================
# TIC TAC TOE
# ============================================================

@dp.callback_query(F.data.startswith("t:"))
async def ttt_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "t")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await ttt_callback_locked(call)


async def ttt_callback_locked(call):
    parts = parse_callback(call.data, "t")

    if not parts:
        await call.answer("Некорректное действие.")
        return

    _, action, gid, *extra = parts
    game = get_game(gid)

    if not game or game["type"] != "ttt":
        await call.answer("Игра недоступна.", show_alert=True)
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
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 2:
            await safe_edit(
                call,
                "⭕ Крестики-нолики!\n\n"
                f"❌ {game['names'][game['players'][0]]}\n"
                f"⭕ {game['names'][game['players'][1]]}\n\n"
                "Первый ход — крестики.",
                ttt_keyboard(gid, game["board"]),
            )

        else:
            await safe_edit(
                call,
                "⭕ Крестики-нолики!\n\n"
                f"Первый игрок: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                join_keyboard("t", gid),
            )

        return

    if action != "move":
        await call.answer("Неизвестное действие.")
        return

    if len(game["players"]) < 2:
        await call.answer("Ожидаем второго игрока.")
        return

    if uid not in game["players"]:
        await call.answer("Ты не участвуешь.", show_alert=True)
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
        await call.answer("Клетка занята!")
        return

    expected = game["players"][
        0 if game["turn"] == "X" else 1
    ]

    if uid != expected:
        await call.answer("Сейчас не твой ход!")
        return

    game["board"][index] = game["turn"]

    wins = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6),
    ]

    winner = None
    winning_line = None

    for line in wins:
        a, b, c = line

        if (
            game["board"][a]
            and game["board"][a] == game["board"][b]
            == game["board"][c]
        ):
            winner = game["board"][a]
            winning_line = line
            break

    if winner:
        winner_id = game["players"][
            0 if winner == "X" else 1
        ]

        save_game(gid)
        await call.answer("Победа!")

        await safe_edit(
            call,
            f"🏆 Победил {game['names'][winner_id]} ({winner})!",
            ttt_keyboard(
                gid,
                game["board"],
                winning_line,
            ),
        )

        remove_game(gid)
        return

    if all(game["board"]):
        save_game(gid)
        await call.answer("Ничья!")

        await safe_edit(
            call,
            "🤝 Ничья!",
            ttt_keyboard(gid, game["board"]),
        )

        remove_game(gid)
        return

    game["turn"] = (
        "O" if game["turn"] == "X" else "X"
    )

    save_game(gid)
    await call.answer("Ход сделан!")

    await safe_edit(
        call,
        "⭕ Крестики-нолики!\n\n"
        f"❌ {game['names'][game['players'][0]]}\n"
        f"⭕ {game['names'][game['players'][1]]}\n\n"
        f"Сейчас ход: {game['turn']}",
        ttt_keyboard(gid, game["board"]),
    )


# ============================================================
# TIC TAC TOE V2 — STATE CAN BE RESTORED FROM BUTTON DATA
# ============================================================

@dp.callback_query(F.data.startswith("t2:"))
async def ttt_callback_v2(call: CallbackQuery):
    parts = parse_callback(call.data, "t2")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await ttt_callback_v2_locked(call)


async def ttt_callback_v2_locked(call):
    parts = parse_callback(call.data, "t2")

    if not parts:
        await call.answer("Некорректное действие.", show_alert=True)
        return

    _, action, gid, *extra = parts
    uid = call.from_user.id
    now = time.time()

    if action == "join":
        if len(extra) not in (1, 2):
            await call.answer("Некорректная кнопка.", show_alert=True)
            return

        try:
            created = int(extra[0])
            first_player = (
                _ttt_from_base36(extra[1])
                if len(extra) == 2
                else None
            )
        except (ValueError, TypeError):
            await call.answer("Некорректные данные игры.", show_alert=True)
            return

        if created > now + 60 or now - created >= GAME_TTL:
            await call.answer("⌛ Время этой игры истекло.", show_alert=True)
            return

        game = get_game(gid)

        if game is None:
            players = [first_player] if first_player is not None else []
            game = _ttt_recovered_game(
                created,
                players,
                [""] * 9,
            )
            games[gid] = game

        if (
            game.get("type") != "ttt"
            or int(game.get("created", 0)) != created
        ):
            await call.answer("Игра недоступна.", show_alert=True)
            return

        if first_player is not None:
            if not game["players"]:
                game["players"] = [first_player]
                game["names"].setdefault(first_player, "Игрок 1")
            elif int(game["players"][0]) != first_player:
                await call.answer("Эта кнопка уже устарела.", show_alert=True)
                return

        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "⭕ Крестики-нолики!\n\n"
                f"Первый игрок: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                ttt_join_keyboard_v2(
                    gid,
                    created,
                    first_player=uid,
                ),
            )
        else:
            p1, p2 = game["players"]
            game["turn"] = "X"
            save_game(gid)

            await safe_edit(
                call,
                "⭕ Крестики-нолики!\n\n"
                f"❌ {game['names'].get(p1, 'Игрок 1')}\n"
                f"⭕ {game['names'].get(p2, 'Игрок 2')}\n\n"
                "Первый ход — крестики.",
                ttt_keyboard_v2(gid, game),
            )

        return

    if action != "move" or len(extra) != 5:
        await call.answer("Неизвестное действие.", show_alert=True)
        return

    try:
        p1 = _ttt_from_base36(extra[0])
        p2 = _ttt_from_base36(extra[1])
        created = int(extra[2])
        board_from_button = _ttt_decode_board(extra[3])
        index = int(extra[4])
    except (ValueError, TypeError):
        await call.answer("Некорректные данные хода.", show_alert=True)
        return

    if (
        board_from_button is None
        or p1 == p2
        or not 0 <= index < 9
        or created > now + 60
        or now - created >= GAME_TTL
    ):
        await call.answer("Игра недоступна или её время истекло.", show_alert=True)
        return

    game = get_game(gid)

    if game is None:
        game = _ttt_recovered_game(
            created,
            [p1, p2],
            board_from_button,
        )
        games[gid] = game

    if (
        game.get("type") != "ttt"
        or int(game.get("created", 0)) != created
        or [int(player) for player in game.get("players", [])] != [p1, p2]
    ):
        await call.answer("Игра недоступна.", show_alert=True)
        return

    if game.get("board") != board_from_button:
        await call.answer(
            "Поле уже обновилось. Нажми на актуальную клетку.",
            show_alert=True,
        )
        return

    winner_before, _ = ttt_find_winner(board_from_button)

    if winner_before or all(board_from_button):
        await call.answer("Игра уже завершена.", show_alert=True)
        return

    if uid not in (p1, p2):
        await call.answer("Ты не участвуешь.", show_alert=True)
        return

    x_count = board_from_button.count("X")
    o_count = board_from_button.count("O")

    if x_count not in (o_count, o_count + 1):
        await call.answer("Состояние игры повреждено.", show_alert=True)
        return

    turn = "X" if x_count == o_count else "O"
    expected_player = p1 if turn == "X" else p2

    if uid != expected_player:
        await call.answer("Сейчас не твой ход!")
        return

    if board_from_button[index]:
        await call.answer("Клетка занята!")
        return

    game.setdefault("names", {})
    game["names"].setdefault(p1, "Игрок 1")
    game["names"].setdefault(p2, "Игрок 2")
    game["names"][uid] = game["names"].get(uid) or player_name(call.from_user)
    game["board"][index] = turn

    winner, winning_line = ttt_find_winner(game["board"])

    if winner:
        winner_id = p1 if winner == "X" else p2
        save_game(gid)
        await call.answer("Победа!")

        await safe_edit(
            call,
            f"🏆 Победил {game['names'].get(winner_id, 'Игрок')} ({winner})!",
            ttt_keyboard_v2(gid, game),
        )

        remove_game(gid)
        return

    if all(game["board"]):
        save_game(gid)
        await call.answer("Ничья!")

        await safe_edit(
            call,
            "🤝 Ничья!",
            ttt_keyboard_v2(gid, game),
        )

        remove_game(gid)
        return

    game["turn"] = "O" if turn == "X" else "X"
    save_game(gid)
    await call.answer("Ход сделан!")

    await safe_edit(
        call,
        "⭕ Крестики-нолики!\n\n"
        f"❌ {game['names'].get(p1, 'Игрок 1')}\n"
        f"⭕ {game['names'].get(p2, 'Игрок 2')}\n\n"
        f"Сейчас ход: {game['turn']}",
        ttt_keyboard_v2(gid, game),
    )



# ============================================================
# DICE
# ============================================================

@dp.callback_query(F.data.startswith("d:"))
async def dice_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "d")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await dice_callback_locked(call)


async def dice_callback_locked(call):
    parts = parse_callback(call.data, "d")

    if not parts:
        await call.answer("Некорректное действие.")
        return

    _, action, gid, *extra = parts
    game = get_game(gid)

    if not game or game["type"] != "dice":
        await call.answer("Игра недоступна.", show_alert=True)
        return

    if action != "join":
        await call.answer("Неизвестное действие.")
        return

    uid = call.from_user.id

    if uid in game["rolled"]:
        await call.answer("Ты уже бросил кубик!")
        return

    if uid not in game["players"]:
        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

    game["rolled"][uid] = secrets.randbelow(12) + 1
    save_game(gid)

    await call.answer("🎲 Кубик брошен!")

    if len(game["rolled"]) < 2:
        await safe_edit(
            call,
            f"🎲 {game['names'][uid]} выбросил: "
            f"{game['rolled'][uid]}\n\n"
            "Ожидаем второго игрока...",
            join_keyboard("d", gid, "🎲 Присоединиться и бросить"),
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
        f"{result}",
    )

    remove_game(gid)


# ============================================================
# COIN
# ============================================================

@dp.callback_query(F.data.startswith("c:"))
async def coin_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "c")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await coin_callback_locked(call)


async def coin_callback_locked(call):
    parts = parse_callback(call.data, "c")

    if not parts:
        await call.answer("Некорректное действие.")
        return

    _, action, gid, *extra = parts
    game = get_game(gid)

    if not game or game["type"] != "coin":
        await call.answer("Игра недоступна.", show_alert=True)
        return

    uid = call.from_user.id

    # --------------------------------------------------------
    # JOIN MULTIPLAYER
    # --------------------------------------------------------

    if action == "join":
        if game.get("mode") == "single":
            await call.answer("Игра уже запущена одним игроком.")
            return

        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "🪙 Орёл или решка!\n\n"
                f"Первый игрок: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                coin_join_keyboard(gid),
            )
        else:
            await safe_edit(
                call,
                "🪙 Орёл или решка!\n\n"
                f"Первый игрок: {game['names'][game['players'][0]]}\n"
                f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
                "Выбирайте сторону!",
                coin_keyboard(gid),
            )

        return

    # --------------------------------------------------------
    # SINGLE PLAYER MODE
    # --------------------------------------------------------

    if action == "single":
        if game["players"]:
            await call.answer(
                "Эта игра уже началась.",
                show_alert=True,
            )
            return

        game["mode"] = "single"
        game["players"] = [uid]
        game["names"][uid] = player_name(call.from_user)
        game["coin_choices"] = {}
        game["resolving"] = False

        save_game(gid)

        await call.answer("Одиночная игра запущена!")

        await safe_edit(
            call,
            "🪙 Орёл или решка — одиночная игра!\n\n"
            f"Игрок: {game['names'][uid]}\n\n"
            "Выбери сторону монетки:",
            coin_keyboard(gid),
        )

        return

    # --------------------------------------------------------
    # CHOOSE SIDE
    # --------------------------------------------------------

    if action != "pick":
        await call.answer("Неизвестное действие.")
        return

    if uid not in game["players"]:
        await call.answer("Ты не участвуешь.", show_alert=True)
        return

    if game.get("resolving"):
        await call.answer("Монетка уже подбрасывается!")
        return

    if uid in game["coin_choices"]:
        await call.answer("Ты уже выбрал!")
        return

    choice = extra[0] if extra else ""

    if choice not in ("heads", "tails"):
        await call.answer("Неверный выбор.", show_alert=True)
        return

    game["coin_choices"][uid] = choice
    save_game(gid)

    await call.answer("Выбор принят!")

    labels = {
        "heads": "🪙 Орёл",
        "tails": "⚫ Решка",
    }

    # --------------------------------------------------------
    # SINGLE PLAYER RESULT
    # --------------------------------------------------------

    if game.get("mode") == "single":
        game["resolving"] = True
        result = secrets.choice(("heads", "tails"))
        guessed = choice == result

        save_game(gid)

        if guessed:
            outcome = "🏆 Ты угадал!"
        else:
            outcome = "😅 Не угадал!"

        await safe_edit(
            call,
            "🪙 Монетка остановилась!\n\n"
            f"Твой выбор: {labels[choice]}\n"
            f"Выпало: {labels[result]}\n\n"
            f"{outcome}",
        )

        remove_game(gid)
        return

    # --------------------------------------------------------
    # MULTIPLAYER RESULT
    # --------------------------------------------------------

    if len(game["coin_choices"]) < 2:
        await safe_edit(
            call,
            f"🪙 {game['names'][uid]} уже выбрал сторону.\n"
            "Ожидаем второго игрока...",
            coin_keyboard(gid),
        )
        return

    game["resolving"] = True
    save_game(gid)

    p1, p2 = game["players"]
    c1 = game["coin_choices"][p1]
    c2 = game["coin_choices"][p2]

    result = secrets.choice(("heads", "tails"))

    winners = []

    if c1 == result:
        winners.append(game["names"][p1])

    if c2 == result:
        winners.append(game["names"][p2])

    if len(winners) == 2:
        outcome = "🏆 Оба угадали!"
    elif len(winners) == 1:
        outcome = f"🏆 Угадал: {winners[0]}!"
    else:
        outcome = "😅 Никто не угадал!"

    await safe_edit(
        call,
        "🪙 Монетка остановилась!\n\n"
        f"{game['names'][p1]} выбрал: {labels[c1]}\n"
        f"{game['names'][p2]} выбрал: {labels[c2]}\n\n"
        f"Выпало: {labels[result]}\n\n"
        f"{outcome}",
    )

    remove_game(gid)


# ============================================================
# GUESS ANIMAL
# ============================================================

@dp.callback_query(F.data.startswith("a:"))
async def animal_callback(call: CallbackQuery):
    parts = parse_callback(call.data, "a")

    if not parts:
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]

    async with get_game_lock(gid):
        await animal_callback_locked(call)


async def animal_callback_locked(call):
    parts = parse_callback(call.data, "a")

    if not parts:
        await call.answer("Некорректное действие.")
        return

    _, action, gid, *extra = parts
    game = get_game(gid)

    if not game or game["type"] != "animal":
        await call.answer("Игра недоступна.", show_alert=True)
        return

    if game.get("finished"):
        await call.answer("Игра уже завершена!", show_alert=True)
        return

    animals = game["animals"]
    uid = call.from_user.id

    # --------------------------------------------------------
    # JOIN
    # --------------------------------------------------------

    if action == "join":
        if uid in game["players"]:
            await call.answer("Ты уже в игре!")
            return

        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "🐾 Угадай животное!\n\n"
                f"Первый игрок: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                join_keyboard("a", gid, "🐾 Присоединиться"),
            )
            return

        await safe_edit(
            call,
            "🐾 Угадай животное!\n\n"
            f"Первый игрок: {game['names'][game['players'][0]]}\n"
            f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
            "Первый игрок, выбери животное тайно.",
            animal_secret_keyboard(gid, animals),
        )

        return

    # --------------------------------------------------------
    # SECRET ANIMAL
    # --------------------------------------------------------

    if action == "secret":
        if not game["players"] or uid != game["players"][0]:
            await call.answer(
                "Загадывает только первый игрок!",
                show_alert=True,
            )
            return

        if len(game["players"]) < 2:
            await call.answer(
                "Сначала дождись второго игрока.",
                show_alert=True,
            )
            return

        if game["secret"] is not None:
            await call.answer("Животное уже загадано!")
            return

        try:
            index = int(extra[0])
        except (ValueError, IndexError):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        if not 0 <= index < len(animals):
            await call.answer("Неверное животное.", show_alert=True)
            return

        game["secret"] = index
        game["remaining"] = list(range(len(animals)))
        game["last_answer"] = None

        save_game(gid)

        await call.answer("Животное загадано!")

        await safe_edit(
            call,
            "🐾 Начинаем игру!\n\n"
            f"Первый игрок: {game['names'][game['players'][0]]}\n"
            f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
            "Второй игрок задаёт вопросы самостоятельно.\n"
            "Первый игрок отвечает кнопками «Да» и «Нет».\n\n"
            "Второй игрок убирает неподходящих животных.\n"
            "Если нажмёт на загаданное — проиграет!\n\n"
            f"Осталось животных: {len(game['remaining'])}",
            animal_game_keyboard(
                gid,
                animals,
                game["remaining"],
            ),
        )

        return

    # --------------------------------------------------------
    # ANSWER YES / NO
    # --------------------------------------------------------

    if action == "answer":
        if len(game["players"]) < 2:
            await call.answer("Ожидаем второго игрока.")
            return

        if uid != game["players"][0]:
            await call.answer(
                "Отвечать может только первый игрок!",
                show_alert=True,
            )
            return

        if game["secret"] is None:
            await call.answer(
                "Сначала загадай животное.",
                show_alert=True,
            )
            return

        answer = extra[0] if extra else ""

        if answer not in ("yes", "no"):
            await call.answer("Неизвестный ответ.", show_alert=True)
            return

        game["last_answer"] = answer
        save_game(gid)

        answer_text = "✅ Да" if answer == "yes" else "❌ Нет"

        await call.answer("Ответ отправлен!")

        await safe_edit(
            call,
            "🐾 Угадай животное!\n\n"
            f"Ответ первого игрока: {answer_text}\n\n"
            "Второй игрок, продолжай задавать вопросы "
            "и убирать неподходящих животных.\n\n"
            f"Осталось животных: {len(game['remaining'])}",
            animal_game_keyboard(
                gid,
                animals,
                game["remaining"],
            ),
        )

        return

    # --------------------------------------------------------
    # REMOVE ANIMAL
    # --------------------------------------------------------

    if action == "remove":
        if len(game["players"]) < 2:
            await call.answer("Ожидаем второго игрока.")
            return

        if uid != game["players"][1]:
            await call.answer(
                "Убирать животных может только второй игрок!",
                show_alert=True,
            )
            return

        if game["secret"] is None:
            await call.answer(
                "Первый игрок ещё не загадал животное.",
                show_alert=True,
            )
            return

        try:
            index = int(extra[0])
        except (ValueError, IndexError):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        if not 0 <= index < len(animals):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        if index not in game["remaining"]:
            await call.answer("Это животное уже убрано!")
            return

        chosen = animals[index]

        # Игрок выбрал загаданное животное.
        if index == game["secret"]:
            game["finished"] = True
            save_game(gid)

            await call.answer(
                "❌ Вы не угадали!\n\n"
                f"Загаданное животное: {chosen}",
                show_alert=True,
            )

            await safe_edit(
                call,
                "🏁 Игра завершена!\n\n"
                f"❌ {game['names'][game['players'][1]]} проиграл!\n\n"
                "❌ Вы не угадали!\n"
                f"Загаданное животное: {chosen}",
                None,
            )

            remove_game(gid)
            return

        game["remaining"].remove(index)
        save_game(gid)

        # Осталось только загаданное животное.
        if len(game["remaining"]) == 1:
            last_animal = animals[game["remaining"][0]]
            game["finished"] = True
            save_game(gid)

            await call.answer(
                "🏆 Ты победил!\n\n"
                f"Загаданное животное: {last_animal}",
                show_alert=True,
            )

            await safe_edit(
                call,
                "🏁 Игра завершена!\n\n"
                f"🏆 {game['names'][game['players'][1]]} победил!\n"
                f"Загаданное животное: {last_animal}",
                None,
            )

            remove_game(gid)
            return

        await call.answer("❌ Животное убрано!")

        answer_text = ""

        if game.get("last_answer") == "yes":
            answer_text = "\nПоследний ответ: ✅ Да"
        elif game.get("last_answer") == "no":
            answer_text = "\nПоследний ответ: ❌ Нет"

        await safe_edit(
            call,
            "🐾 Угадай животное!\n\n"
            "❌ Животное убрано из списка."
            f"{answer_text}\n\n"
            "Продолжай задавать вопросы и выбирать!\n\n"
            f"Осталось животных: {len(game['remaining'])}",
            animal_game_keyboard(
                gid,
                animals,
                game["remaining"],
            ),
        )

        return

    await call.answer("Неизвестное действие.")


# ============================================================
# BOX OPEN
# ============================================================

@dp.callback_query(F.data.startswith("b:open:"))
async def open_box(call: CallbackQuery):
    parts = parse_callback(call.data, "b")

    if not parts or parts[1] != "open":
        await call.answer("Некорректная кнопка.", show_alert=True)
        return

    gid = parts[2]
    box = get_box(gid)

    if not box:
        await call.answer(
            "⌛ Коробка уже недоступна.",
            show_alert=True,
        )
        return

    remaining = format_remaining(box["expires"])

    if not box["private"]:
        await call.answer(
            "📦 Секретная коробка!\n\n"
            f"{box['secret']}\n\n"
            f"⏳ Осталось: {remaining}",
            show_alert=True,
        )
        return

    username = (
        call.from_user.username or ""
    ).lower()

    if not username or username != box["target"]:
        await call.answer(
            "⛔ Вам нельзя это смотреть!",
            show_alert=True,
        )
        return

    await call.answer(
        "🔒 Твой секрет:\n\n"
        f"{box['secret']}\n\n"
        f"⏳ Осталось: {remaining}",
        show_alert=True,
    )

    delete_box(gid)


# ============================================================
# START
# ============================================================
@dp.message(Command("ball"))
async def magic_ball_command(message: Message):
    parts = (message.text or "").split(maxsplit=1)
    question = parts[1].strip() if len(parts) > 1 else ""

    if not question:
        await message.reply("🔮 Напиши вопрос после команды /ball")
        return

    answer = magic_ball_random_answer()
    await message.reply(
        "🔮 Магический шар отвечает!\n\n"
        f"❓ {question[:300]}\n\n"
        f"✨ {answer}!"
    )


@dp.message(CommandStart())
async def start(message: Message):
    start_parts = (message.text or "").split(maxsplit=1)
    payload = start_parts[1].strip() if len(start_parts) > 1 else ""
    if payload.startswith("detective_"):
        await handle_detective_start(message, payload[len("detective_"):])
        return

    await message.answer(
        "🎮 UGRAX Games\n\n"
        "Чтобы открыть список игр, напиши в любом чате:\n"
        "@UGRAXGamesBot\n\n"
        "🔮 Магический шар в личном чате:\n"
        "/ball твой вопрос\n\n"
        "❤️ Сердечко:\n"
        "@UGRAXGamesBot сердечко\n\n"
        "📦 Обычная коробка:\n"
        "@UGRAXGamesBot коробка секрет\n\n"
        "🔒 Личная коробка:\n"
        "@UGRAXGamesBot бокс @username секрет\n\n"
        "⏳ Коробки действуют 3 часа.\n\n"
        "🕵️ Детектив для двоих: /detective"
    )


# ============================================================
# PERIODIC CLEANUP
# ============================================================

async def cleanup_loop():
    while True:
        try:
            cleanup_expired()
        except Exception as error:
            print(f"Cleanup error: {error}")

        await asyncio.sleep(300)


# ============================================================
# WEBHOOK
# ============================================================

async def health(request):
    return web.Response(text="UGRAX Games is running!")


async def detective_home(request):
    page = Path(__file__).with_name("detective_home.html")
    if not page.exists():
        raise web.HTTPNotFound(text="Detective website is not deployed")
    response = web.FileResponse(page)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


async def webhook_registration_loop():
    """Register Telegram webhook without blocking the HTTP server startup."""
    while True:
        try:
            await bot.set_webhook(
                url=f"{BASE_URL.rstrip('/')}{WEBHOOK_PATH}",
                secret_token=SECRET,
                allowed_updates=dp.resolve_used_update_types(),
            )
            print("Telegram webhook registered successfully.", flush=True)
            return
        except Exception as error:
            print(
                f"Telegram webhook registration failed: {type(error).__name__}: {error}",
                flush=True,
            )
            await asyncio.sleep(30)


async def on_startup(app):
    global cleanup_task, webhook_task

    init_database()

    # Start serving HTTP immediately. Telegram API availability must not
    # prevent Render's port from opening and the health endpoint responding.
    cleanup_task = asyncio.create_task(cleanup_loop())
    webhook_task = asyncio.create_task(webhook_registration_loop())

    print("UGRAX Games startup complete.", flush=True)


async def on_shutdown(app):
    global cleanup_task, webhook_task

    tasks = [task for task in (cleanup_task, webhook_task) if task]
    for task in tasks:
        task.cancel()

    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)

    for task in list(heart_tasks.values()):
        task.cancel()

    if heart_tasks:
        await asyncio.gather(
            *heart_tasks.values(),
            return_exceptions=True,
        )

    await bot.delete_webhook()
    await bot.session.close()


# ============================================================
# APP
# ============================================================

async def main():
    app = web.Application()
    setup_games_web(app)

    app.router.add_get("/", detective_home)
    app.router.add_get("/health", health)

    handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=SECRET,
    )

    handler.register(
        app,
        path=WEBHOOK_PATH,
    )

    setup_application(
        app,
        dp,
        bot=bot,
    )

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
