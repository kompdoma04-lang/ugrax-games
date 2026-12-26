
import os
import asyncio
import random
import uuid
import time
import sqlite3
import json
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery, InlineQueryResultArticle, InputTextMessageContent,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, Message,
)
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramBadRequest
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application


# =============== SETTINGS ===============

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

games = {}
ttt_locks = {}
animal_locks = {}

# Задачи анимации сердечка
heart_tasks = {}


# =============== HEART ANIMATION ===============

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
        # Три цикла анимации в одном сообщении
        for _ in range(3):
            for emoji in frames:
                await asyncio.sleep(0.7)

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


def start_heart_animation(inline_message_id):
    old_task = heart_tasks.get(inline_message_id)

    # Не запускаем вторую анимацию для того же сообщения
    if old_task and not old_task.done():
        return False

    task = asyncio.create_task(
        animate_heart(inline_message_id)
    )

    heart_tasks[inline_message_id] = task
    return True


@dp.callback_query(F.data == "heart:start")
async def heart_start(call: CallbackQuery):
    if not call.inline_message_id:
        await call.answer(
            "Не удалось получить сообщение.",
            show_alert=True,
        )
        return

    started = start_heart_animation(call.inline_message_id)

    if started:
        await call.answer("❤️ Сердечко запущено!")
    else:
        await call.answer("❤️ Сердечко уже пульсирует!")


# =============== DATABASE ===============

def db_connect():
    return sqlite3.connect(DB_PATH, timeout=30)


def init_database():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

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

        db.execute("""
            CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created REAL NOT NULL
            )
        """)

        columns = [
            row[1]
            for row in db.execute(
                "PRAGMA table_info(boxes)"
            ).fetchall()
        ]

        if "private" not in columns:
            db.execute(
                "ALTER TABLE boxes ADD COLUMN private INTEGER NOT NULL DEFAULT 1"
            )

        db.commit()

    load_games()
    print("Database initialized!")


# =============== GAME STORAGE ===============

def normalize_game(game):
    for field in ("names", "choices", "rolled", "coin_choices"):
        if field in game and isinstance(game[field], dict):
            game[field] = {
                int(k): v for k, v in game[field].items()
            }

    if "rolling" in game:
        rolling = set(game["rolling"])

        for uid in rolling:
            if uid not in game.get("rolled", {}):
                game.setdefault("rolled", {})[uid] = random.randint(1, 6)

        game["rolling"] = set()

    if game.get("type") == "animal":
        game.setdefault("finished", False)
        game.setdefault("answers", 0)
        game.setdefault(
            "remaining",
            list(range(len(game.get("animals", []))))
        )

    return game


def save_game(gid):
    game = games.get(gid)

    if not game:
        return

    data = json.dumps(
        game,
        ensure_ascii=False,
        default=list,
    )

    with db_connect() as db:
        db.execute(
            """
            INSERT OR REPLACE INTO games (id, data, created)
            VALUES (?, ?, ?)
            """,
            (gid, data, game["created"]),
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
        if now - created > GAME_TTL:
            continue

        try:
            games[gid] = normalize_game(json.loads(raw_data))
        except Exception as error:
            print(f"Could not restore game {gid}: {error}")

    print(f"Restored {len(games)} games")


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

            if time.time() - created > GAME_TTL:
                remove_game(gid)
                return None

            game = normalize_game(json.loads(raw_data))
            games[gid] = game

        except Exception as error:
            print(f"Game recovery error {gid}: {error}")
            return None

    if time.time() - game["created"] > GAME_TTL:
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


# =============== BOX DATABASE ===============

def create_box(gid, secret_text, target=None):
    now = time.time()

    with db_connect() as db:
        db.execute(
            """
            INSERT INTO boxes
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
            FROM boxes WHERE id = ?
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
    seconds = max(0, int(expires - time.time()))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)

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

    except TelegramBadRequest as error:
        print(f"Message edit failed: {error}")


def join_keyboard(prefix, gid, label="🎮 Присоединиться"):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text=label,
                callback_data=f"{prefix}:join:{gid}",
            )
        ]]
    )


# =============== KEYBOARDS ===============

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
        label = f"🔴{value}" if i in winning_line else (value or "▫️")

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


# =============== ANIMALS DATABASE ===============

ANIMAL_POOL = [
    "🐶 Собака", "🐱 Кошка", "🐻 Медведь", "🦊 Лиса", "🐺 Волк",
    "🐰 Кролик", "🦁 Лев", "🐯 Тигр", "🐸 Лягушка", "🐵 Обезьяна",
    "🐼 Панда", "🐨 Коала", "🐮 Корова", "🐷 Свинья", "🐴 Лошадь",
    "🐘 Слон", "🦒 Жираф", "🦓 Зебра", "🐧 Пингвин", "🐬 Дельфин",
    "🦈 Акула", "🐊 Крокодил", "🐢 Черепаха", "🐍 Змея", "🦅 Орёл",
    "🦉 Сова", "🦜 Попугай", "🦚 Павлин", "🦩 Фламинго", "🦢 Лебедь",
    "🦆 Утка", "🐔 Курица", "🐓 Петух", "🦃 Индейка", "🦇 Летучая мышь",
    "🐿️ Белка", "🦔 Ёж", "🦝 Енот", "🦡 Барсук", "🦨 Скунс",
    "🦦 Выдра", "🦥 Ленивец", "🦘 Кенгуру", "🐪 Верблюд", "🦏 Носорог",
    "🦛 Бегемот", "🐃 Буйвол", "🐂 Бык", "🐑 Овца", "🐐 Коза",
    "🦌 Олень", "🫎 Лось", "🐗 Кабан", "🐀 Крыса", "🐁 Мышь",
    "🐹 Хомяк", "🦫 Бобр", "🦙 Лама", "🦣 Мамонт", "🐆 Леопард",
    "🐅 Ягуар", "🐆 Гепард", "🦍 Горилла", "🦧 Орангутан", "🐒 Мартышка",
    "🐜 Муравей", "🐝 Пчела", "🦋 Бабочка", "🐌 Улитка", "🪲 Жук",
    "🦂 Скорпион", "🕷️ Паук", "🐙 Осьминог", "🦑 Кальмар", "🦀 Краб",
    "🦞 Лобстер", "🦐 Креветка", "🐠 Рыба", "🐡 Рыба-шар", "🐳 Кит",
    "🐋 Синий кит", "🦭 Тюлень", "🦎 Ящерица", "🦖 Динозавр",
    "🦕 Длинношеий динозавр", "🦤 Дронт", "🐦 Воробей", "🐦‍⬛ Ворон",
    "🦬 Зубр", "🐏 Баран", "🐎 Мустанг", "🦫 Капибара", "🐒 Лемур",
    "🦔 Дикобраз", "🐦 Журавль", "🐦 Аист", "🦉 Филин", "🐩 Пудель",
    "🐈‍⬛ Чёрная кошка", "🦌 Северный олень", "🐕 Дикая собака",
    "🦮 Собака-поводырь", "🐦 Тукан", "🦚 Фазан", "🦇 Крылан",
    "🐊 Аллигатор", "🐍 Питон", "🦎 Хамелеон", "🐟 Лосось",
    "🐟 Форель", "🐠 Рыба-клоун", "🐬 Морская свинья", "🦜 Какаду",
    "🐦 Синица", "🐦 Голубь", "🦅 Сокол", "🦅 Ястреб", "🦢 Гусь",
    "🐐 Горный козёл", "🦌 Косуля", "🐾 Росомаха", "🦦 Морская выдра",
    "🐿️ Бурундук", "🐀 Песчанка", "🐹 Морская свинка", "🐒 Шимпанзе",
    "🐜 Термит", "🪰 Муха", "🦟 Комар", "🪳 Таракан", "🦗 Сверчок",
    "🐛 Гусеница", "🐞 Божья коровка", "🪱 Червь", "🪼 Медуза",
    "🪸 Коралловый полип", "🐚 Морская раковина", "🐌 Морской слизень",
]

ANIMAL_COUNT = 20


def create_animal_game():
    selected = random.sample(ANIMAL_POOL, ANIMAL_COUNT)

    return create_game(
        "animal",
        secret=None,
        animals=selected,
        remaining=list(range(ANIMAL_COUNT)),
        answers=0,
        finished=False,
    )


def animal_secret_keyboard(gid, animals):
    rows = []

    for i in range(0, len(animals), 4):
        rows.append([
            InlineKeyboardButton(
                text=animals[index],
                callback_data=f"a:secret:{gid}:{index}",
            )
            for index in range(i, min(i + 4, len(animals)))
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def animal_play_keyboard(gid, animals, remaining):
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
        rows.append([
            InlineKeyboardButton(
                text=animals[index] if index in remaining else "❌",
                callback_data=f"a:remove:{gid}:{index}",
            )
            for index in range(i, min(i + 4, len(animals)))
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# =============== INLINE MENU ===============

@dp.inline_query()
async def inline_games(query: InlineQuery):
    search = query.query.strip().lower()
    results = []

    # БЬЮЩЕЕСЯ СЕРДЕЧКО
    if search in ("сердечко", "сердце", "heart"):
        results.append(make_article(
            "heart_animation",
            "❤️ Бьющееся сердечко",
            "Нажми кнопку, чтобы запустить пульсацию",
            "❤️",
            heart_keyboard(),
        ))

        await query.answer(
            results,
            cache_time=0,
            is_personal=True,
        )
        return

    if search == "бокс":
        results.append(make_article(
            "box_help",
            "🔒 Личная коробка",
            "Только для конкретного пользователя",
            "🔒 Личная коробка:\n\n"
            "@UGRAXGamesBot бокс @username секрет\n\n"
            "Открыть её сможет только указанный пользователь.\n"
            "⏳ Коробка действует 3 часа.",
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    if search == "коробка":
        results.append(make_article(
            "box_public_help",
            "📦 Обычная коробка",
            "Доступна всем",
            "📦 Обычная коробка:\n\n"
            "@UGRAXGamesBot коробка секрет\n\n"
            "Секрет увидит только тот, кто нажмёт кнопку.\n"
            "⏳ Коробка действует 3 часа.",
        ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    if search.startswith("бокс ") or search.startswith("коробка "):
        parts = query.query.strip().split(maxsplit=2)
        command = parts[0].lower()

        if len(parts) < 2 or not parts[-1].strip():
            results.append(make_article(
                "box_error",
                "❗ Не хватает текста",
                "Добавь секретное сообщение",
                "Примеры:\n\n"
                "@UGRAXGamesBot коробка Привет!\n"
                "@UGRAXGamesBot бокс @username Привет!",
            ))

        elif command == "коробка":
            secret_text = " ".join(parts[1:])[:120]
            gid = new_id()
            create_box(gid, secret_text)

            results.append(make_article(
                f"box_{gid}",
                "📦 Обычная коробка",
                "Открыть смогут все",
                "📦 Тебе отправили коробку!\n\n"
                "Нажми кнопку, чтобы открыть секрет.\n"
                "Секрет увидит только нажавший.\n"
                "⏳ Срок действия — 3 часа.",
                InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="🔓 Открыть коробку",
                        callback_data=f"b:open:{gid}",
                    )
                ]]),
            ))

        elif command == "бокс":
            if len(parts) < 3 or not parts[1].startswith("@"):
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
                create_box(gid, secret_text, target)

                results.append(make_article(
                    f"box_{gid}",
                    "🔒 Личная коробка",
                    f"Открыть сможет только @{target}",
                    "🔒 Тебе отправили личную коробку!\n\n"
                    "Нажми кнопку, чтобы открыть её.\n"
                    "⏳ Срок действия — 3 часа.",
                    InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="🔓 Открыть коробку",
                            callback_data=f"b:open:{gid}",
                        )
                    ]]),
                ))

        await query.answer(results, cache_time=0, is_personal=True)
        return

    if search in ("кубик", "кубики", "dice"):
        gid = create_game("dice", rolled={}, rolling=set())

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Бросок кубика",
            "Кто выбросит больше?",
            "🎲 Бросок кубика!\n\n"
            "Два игрока бросают кубик. У кого число больше — тот победил!",
            join_keyboard("d", gid, "🎲 Играть"),
        ))

    elif search in ("орел", "орёл", "решка", "монетка", "монета"):
        gid = create_game(
            "coin",
            coin_choices={},
            resolving=False,
        )

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Оба игрока выбирают сторону",
            "🪙 Орёл или решка!\n\n"
            "Оба игрока выбирают сторону монетки.\n"
            "Затем бот подбрасывает монетку!",
            join_keyboard("c", gid, "🪙 Играть"),
        ))

    elif search in ("животное", "животные", "угадай животное"):
        gid = create_animal_game()

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Задавай вопросы и исключай варианты",
            "🐾 Угадай животное!\n\n"
            "Первый игрок загадывает животное.\n"
            "Второй задаёт вопросы, а первый отвечает Да/Нет.\n"
            "Второй постепенно убирает неподходящих животных.",
            join_keyboard("a", gid, "🐾 Играть"),
        ))

    elif not search:
        gid = create_game("rps", choices={})

        results.append(make_article(
            f"rps_{gid}",
            "✊ Камень, ножницы, бумага",
            "Сразись с другим игроком",
            "✊ Камень, ножницы, бумага!\n\n"
            "Два игрока выбирают ход. Побеждает сильнейший!",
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
            join_keyboard("t", gid, "⭕ Играть"),
        ))

        gid = create_animal_game()

        results.append(make_article(
            f"animal_{gid}",
            "🐾 Угадай животное",
            "Загадай животное, а соперник исключит варианты",
            "🐾 Угадай животное!\n\n"
            "Первый игрок загадывает животное.\n"
            "Второй задаёт вопросы и убирает неподходящих животных.",
            join_keyboard("a", gid, "🐾 Играть"),
        ))

        gid = create_game("dice", rolled={}, rolling=set())

        results.append(make_article(
            f"dice_{gid}",
            "🎲 Кубик",
            "Кто выбросит больше?",
            "🎲 Бросок кубика!\n\nУ кого число больше — тот победил!",
            join_keyboard("d", gid, "🎲 Играть"),
        ))

        gid = create_game(
            "coin",
            coin_choices={},
            resolving=False,
        )

        results.append(make_article(
            f"coin_{gid}",
            "🪙 Орёл или решка",
            "Оба игрока выбирают сторону",
            "🪙 Орёл или решка!\n\nОба игрока выбирают сторону.",
            join_keyboard("c", gid, "🪙 Играть"),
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

    await query.answer(
        results,
        cache_time=0,
        is_personal=True,
    )


# =============== ROCK PAPER SCISSORS ===============

@dp.callback_query(F.data.startswith("r:"))
async def rps_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "rps":
        await call.answer(
            "Игра уже недоступна. Создай новую!",
            show_alert=True,
        )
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
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 1:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                f"Игрок 1: {game['names'][uid]}\n"
                "Ожидаем второго игрока...",
                join_keyboard("r", gid, "➕ Присоединиться"),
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

    if action == "pick":
        choice = extra[0] if extra else ""

        if uid not in game["players"]:
            await call.answer(
                "Сначала присоединись к игре.",
                show_alert=True,
            )
            return

        if len(game["players"]) < 2:
            await call.answer(
                "Ожидаем второго игрока.",
                show_alert=True,
            )
            return

        if uid in game["choices"]:
            await call.answer(
                "Ты уже сделал выбор!",
                show_alert=True,
            )
            return

        if choice not in ("rock", "paper", "scissors"):
            await call.answer("Неверный выбор.", show_alert=True)
            return

        game["choices"][uid] = choice
        save_game(gid)

        await call.answer("Выбор принят!")

        if len(game["choices"]) < 2:
            await safe_edit(
                call,
                "✊ Камень, ножницы, бумага!\n\n"
                f"{game['names'][uid]} уже сделал выбор.\n"
                "Ожидаем второго игрока!",
                rps_keyboard(gid),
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
            f"{result}",
        )

        remove_game(gid)


# =============== TIC TAC TOE ===============

@dp.callback_query(F.data.startswith("t:"))
async def ttt_callback(call: CallbackQuery):
    parts = call.data.split(":")

    if len(parts) < 3:
        await call.answer("Некорректный ход!", show_alert=True)
        return

    gid = parts[2]
    lock = ttt_locks.setdefault(gid, asyncio.Lock())

    async with lock:
        await ttt_callback_locked(call)


async def ttt_callback_locked(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "ttt":
        await call.answer(
            "Игра уже недоступна. Создай новую!",
            show_alert=True,
        )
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

        return

    if action != "move":
        await call.answer("Неизвестное действие.", show_alert=True)
        return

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

    expected = game["players"][
        0 if game["turn"] == "X" else 1
    ]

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

    winning_line = None
    winner = None

    for line in wins:
        a, b, c = line

        if board[a] and board[a] == board[b] == board[c]:
            winner = board[a]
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
            f"🏆 Победил {game['names'][winner_id]} ({winner})!\n\n"
            "🔴 Красным отмечена выигрышная линия.",
            ttt_keyboard(gid, board, winning_line),
        )

        remove_game(gid)
        return

    if all(board):
        save_game(gid)
        await call.answer("Ничья!")
        await safe_edit(
            call,
            "🤝 Ничья!",
            ttt_keyboard(gid, board),
        )
        remove_game(gid)
        return

    game["turn"] = "O" if game["turn"] == "X" else "X"
    save_game(gid)

    await call.answer("Ход сделан!")

    await safe_edit(
        call,
        "⭕ Крестики-нолики!\n\n"
        f"❌ {game['names'][game['players'][0]]}\n"
        f"⭕ {game['names'][game['players'][1]]}\n\n"
        f"Сейчас ход: {game['turn']}",
        ttt_keyboard(gid, board),
    )


# =============== DICE ===============

@dp.callback_query(F.data.startswith("d:"))
async def dice_callback(call: CallbackQuery):
    _, action, gid = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "dice":
        await call.answer(
            "Игра уже недоступна. Создай новую!",
            show_alert=True,
        )
        return

    if action != "join":
        await call.answer("Неизвестное действие.", show_alert=True)
        return

    uid = call.from_user.id

    if uid in game["rolled"] or uid in game["rolling"]:
        await call.answer("Ты уже бросил кубик!")
        return

    if uid not in game["players"]:
        if len(game["players"]) >= 2:
            await call.answer("Игра заполнена.", show_alert=True)
            return

        game["players"].append(uid)
        game["names"][uid] = player_name(call.from_user)

    game["rolling"].add(uid)
    save_game(gid)

    await call.answer("🎲 Кидается...")

    await safe_edit(
        call,
        f"🎲 {game['names'][uid]} бросает кубик...\n\n"
        "Ожидаем бросок второго игрока!",
        join_keyboard("d", gid, "🎲 Присоединиться и бросить"),
    )

    await asyncio.sleep(2)

    game = get_game(gid)

    if game is None:
        return

    game["rolling"].discard(uid)

    if uid not in game["rolled"]:
        game["rolled"][uid] = random.randint(1, 6)

    save_game(gid)

    if len(game["rolled"]) < 2:
        await safe_edit(
            call,
            f"🎲 {game['names'][uid]} выбросил: {game['rolled'][uid]}\n\n"
            "Ожидаем второго игрока...",
            join_keyboard("d", gid, "🎲 Присоединиться и бросить"),
        )
        return

    p1, p2 = game["players"]
    n1 = game["rolled"][p1]
    n2 = game["rolled"][p2]

    result = (
        f"🏆 Победил {game['names'][p1]}!"
        if n1 > n2
        else (
            f"🏆 Победил {game['names'][p2]}!"
            if n2 > n1
            else "🤝 Ничья!"
        )
    )

    await safe_edit(
        call,
        "🎲 Результат!\n\n"
        f"{game['names'][p1]}: 🎲 {n1}\n"
        f"{game['names'][p2]}: 🎲 {n2}\n\n"
        f"{result}",
    )

    remove_game(gid)


# =============== COIN ===============

@dp.callback_query(F.data.startswith("c:"))
async def coin_callback(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "coin":
        await call.answer(
            "Игра уже недоступна. Создай новую!",
            show_alert=True,
        )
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
        save_game(gid)

        await call.answer("Ты присоединился!")

        if len(game["players"]) == 2:
            await safe_edit(
                call,
                "🪙 Орёл или решка!\n\n"
                f"Первый игрок: {game['names'][game['players'][0]]}\n"
                f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
                "Теперь оба выбирают сторону!",
                coin_keyboard(gid),
            )

        return

    if action != "pick":
        await call.answer("Неизвестное действие.", show_alert=True)
        return

    if game.get("resolving"):
        await call.answer(
            "Монетка уже подбрасывается!",
            show_alert=True,
        )
        return

    if len(game["players"]) < 2:
        await call.answer("Ожидаем второго игрока.", show_alert=True)
        return

    if uid not in game["players"]:
        await call.answer(
            "Ты не участвуешь в игре.",
            show_alert=True,
        )
        return

    if uid in game["coin_choices"]:
        await call.answer(
            "Ты уже выбрал сторону!",
            show_alert=True,
        )
        return

    chosen = extra[0] if extra else ""

    if chosen not in ("heads", "tails"):
        await call.answer("Неверный выбор.", show_alert=True)
        return

    game["coin_choices"][uid] = chosen
    save_game(gid)

    await call.answer("Твой выбор принят!")

    if len(game["coin_choices"]) < 2:
        await safe_edit(
            call,
            "🪙 Орёл или решка!\n\n"
            f"{game['names'][uid]} уже выбрал сторону.\n"
            "Ожидаем выбор второго игрока...",
            coin_keyboard(gid),
        )
        return

    game["resolving"] = True
    save_game(gid)

    p1, p2 = game["players"]
    c1 = game["coin_choices"][p1]
    c2 = game["coin_choices"][p2]

    choice_names = {
        "heads": "🪙 Орёл",
        "tails": "⚫ Решка",
    }

    await safe_edit(
        call,
        "🪙 Оба игрока сделали выбор!\n\n"
        f"{game['names'][p1]} выбрал: {choice_names[c1]}\n"
        f"{game['names'][p2]} выбрал: {choice_names[c2]}\n\n"
        "🪙 Подбрасываем монетку...",
    )

    await asyncio.sleep(1)

    game = get_game(gid)

    if game is None:
        return

    result = random.choice(["heads", "tails"])
    winners = []

    if c1 == result:
        winners.append(game["names"][p1])

    if c2 == result:
        winners.append(game["names"][p2])

    outcome = (
        "🏆 Оба угадали!"
        if len(winners) == 2
        else (
            f"🏆 Угадал: {winners[0]}!"
            if len(winners) == 1
            else "😅 Никто не угадал!"
        )
    )

    await safe_edit(
        call,
        "🪙 Монетка остановилась!\n\n"
        f"{game['names'][p1]} выбрал: {choice_names[c1]}\n"
        f"{game['names'][p2]} выбрал: {choice_names[c2]}\n\n"
        f"Выпало: {choice_names[result]}\n\n"
        f"{outcome}",
    )

    remove_game(gid)


# =============== GUESS ANIMAL ===============

@dp.callback_query(F.data.startswith("a:"))
async def animal_callback(call: CallbackQuery):
    parts = call.data.split(":")

    if len(parts) < 3:
        await call.answer(
            "Некорректное действие.",
            show_alert=True,
        )
        return

    gid = parts[2]
    lock = animal_locks.setdefault(gid, asyncio.Lock())

    async with lock:
        await animal_callback_locked(call)


async def animal_callback_locked(call: CallbackQuery):
    _, action, gid, *extra = call.data.split(":")
    game = get_game(gid)

    if not game or game["type"] != "animal":
        await call.answer(
            "Игра уже недоступна. Создай новую!",
            show_alert=True,
        )
        return

    game.setdefault("finished", False)

    if game["finished"]:
        await call.answer(
            "🏁 Игра уже завершена!",
            show_alert=True,
        )
        return

    if not game.get("animals"):
        game["animals"] = random.sample(
            ANIMAL_POOL,
            ANIMAL_COUNT,
        )
        game["remaining"] = list(range(ANIMAL_COUNT))
        game["secret"] = None
        game["answers"] = 0
        save_game(gid)

    animals = game["animals"]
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

        if game["secret"] is None:
            await safe_edit(
                call,
                "🐾 Угадай животное!\n\n"
                f"Первый игрок: {game['names'][game['players'][0]]}\n"
                f"Второй игрок: {game['names'][game['players'][1]]}\n\n"
                "Первый игрок, выбери животное тайно.\n"
                "Второй игрок пока ожидает.",
                animal_secret_keyboard(gid, animals),
            )

        else:
            await safe_edit(
                call,
                "🐾 Животное загадано!\n\n"
                "Второй игрок задаёт вопросы.\n"
                "Первый отвечает кнопками Да/Нет.\n\n"
                "Убирай неподходящих животных нажатием на них.\n\n"
                f"Осталось животных: {len(game['remaining'])}",
                animal_play_keyboard(
                    gid,
                    animals,
                    game["remaining"],
                ),
            )

        return

    if action == "secret":
        if not game["players"] or uid != game["players"][0]:
            await call.answer(
                "Загадывает только первый игрок!",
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
        save_game(gid)

        await call.answer("Животное загадано!")

        if len(game["players"]) < 2:
            await safe_edit(
                call,
                "🐾 Животное загадано!\n\n"
                "Отправь игру второму игроку.\n"
                "Он будет задавать вопросы и убирать животных.",
                join_keyboard("a", gid, "🐾 Присоединиться"),
            )

        else:
            await safe_edit(
                call,
                "🐾 Начинаем игру!\n\n"
                "Второй игрок задаёт вопросы.\n"
                "Первый отвечает кнопками Да/Нет.\n\n"
                "Убирай неподходящих животных нажатием на них.\n\n"
                f"Осталось животных: {len(game['remaining'])}",
                animal_play_keyboard(
                    gid,
                    animals,
                    game["remaining"],
                ),
            )

        return

    if action == "answer":
        if len(game["players"]) < 2:
            await call.answer(
                "Ожидаем второго игрока.",
                show_alert=True,
            )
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
            await call.answer("Неверный ответ.", show_alert=True)
            return

        game["answers"] += 1
        save_game(gid)

        answer_text = "✅ Да" if answer == "yes" else "❌ Нет"

        await call.answer("Ответ отправлен!")

        await safe_edit(
            call,
            "🐾 Угадай животное!\n\n"
            f"Последний ответ: {answer_text}\n"
            f"Всего вопросов: {game['answers']}\n\n"
            "Задавай следующий вопрос и убирай неподходящих животных.\n\n"
            f"Осталось животных: {len(game['remaining'])}",
            animal_play_keyboard(
                gid,
                animals,
                game["remaining"],
            ),
        )

        return

    if action == "remove":
        if len(game["players"]) < 2 or uid != game["players"][1]:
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

        remaining = game["remaining"]

        if index not in remaining:
            await call.answer(
                "Это животное уже убрано!",
                show_alert=True,
            )
            return

        if game["answers"] < 1:
            await call.answer(
                "Сначала задай вопрос и дождись ответа!",
                show_alert=True,
            )
            return

        chosen = animals[index]

        if index == game["secret"]:
            game["finished"] = True
            save_game(gid)

            await call.answer(
                f"🎉 Правильно! Ты угадал: {chosen}\n\n"
                f"Вопросов задано: {game['answers']}",
                show_alert=True,
            )

            await safe_edit(
                call,
                "🎉 Игра завершена!\n\n"
                f"🏆 {game['names'][game['players'][1]]} "
                f"угадал животное: {chosen}\n\n"
                f"Вопросов задано: {game['answers']}",
                None,
            )
            return

        remaining.remove(index)

        if len(remaining) == 1:
            last_animal = animals[remaining[0]]
            game["finished"] = True
            save_game(gid)

            await call.answer(
                "🏆 Ты победил!\n\n"
                f"Загаданное животное: {last_animal}\n\n"
                f"Вопросов задано: {game['answers']}",
                show_alert=True,
            )

            await safe_edit(
                call,
                "🏁 Игра завершена!\n\n"
                f"Загаданное животное: {last_animal}\n\n"
                f"Вопросов задано: {game['answers']}",
                None,
            )
            return

        save_game(gid)

        await call.answer("❌ Животное убрано!")

        await safe_edit(
            call,
            "🐾 Угадай животное!\n\n"
            "❌ Животное убрано из списка.\n"
            "Продолжай задавать вопросы!\n\n"
            f"Осталось животных: {len(remaining)}\n"
            f"Вопросов задано: {game['answers']}",
            animal_play_keyboard(
                gid,
                animals,
                remaining,
            ),
        )


# =============== BOX ===============

@dp.callback_query(F.data.startswith("b:open:"))
async def open_box(call: CallbackQuery):
    gid = call.data.split(":")[2]
    box = get_box(gid)

    if not box:
        await call.answer(
            "⌛ Срок действия коробки истёк или она недоступна.",
            show_alert=True,
        )
        return

    remaining = format_remaining(box["expires"])

    if not box["private"]:
        await call.answer(
            f"📦 Секретная коробка!\n\n"
            f"{box['secret']}\n\n"
            f"⏳ Осталось: {remaining}",
            show_alert=True,
        )
        return

    username = (call.from_user.username or "").lower()

    if not username or username != box["target"]:
        await call.answer(
            "⛔ Вам нельзя это смотреть!",
            show_alert=True,
        )
        return

    await call.answer(
        f"🔒 Твой секрет:\n\n"
        f"{box['secret']}\n\n"
        f"⏳ Осталось: {remaining}",
        show_alert=True,
    )

    delete_box(gid)


# =============== START ===============

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🎮 UGRAX Games\n\n"
        "Чтобы открыть список игр, напиши в любом чате:\n"
        "@UGRAXGamesBot\n\n"
        "❤️ Бьющееся сердечко:\n"
        "@UGRAXGamesBot сердечко\n\n"
        "📦 Обычная коробка для всех:\n"
        "@UGRAXGamesBot коробка секрет\n\n"
        "🔒 Личная коробка:\n"
        "@UGRAXGamesBot бокс @username секрет\n\n"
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
    for task in list(heart_tasks.values()):
        task.cancel()

    if heart_tasks:
        await asyncio.gather(
            *heart_tasks.values(),
            return_exceptions=True,
        )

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

    handler.register(
        app,
        path=WEBHOOK_PATH,
    )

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
