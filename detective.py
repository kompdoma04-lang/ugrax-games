import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

from aiogram import F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")
GAME_TTL = 24 * 60 * 60
BOT_USERNAME = "UGRAXGamesBot"

CASES = {
    "museum": {
        "title": "Дело №001 — Пропавший кубок",
        "intro": (
            "Из небольшого музейного зала исчез старинный серебряный кубок. "
            "Витрина цела, двери были закрыты, а сотрудники дают разные показания. "
            "Ваша задача — выяснить, кто переместил экспонат и почему."
        ),
        "suspects": [
            ("curator", "👩‍💼 Ирина — куратор"),
            ("guard", "🧑‍✈️ Павел — охранник"),
            ("restorer", "🧑‍🔧 Максим — реставратор"),
        ],
        "answer": "restorer",
        "clues": [
            ("🔍 Осмотреть витрину", "Замок витрины не повреждён. На бархатной подкладке осталась тонкая золотистая пыль, похожая на ту, что используют в реставрационной мастерской."),
            ("🕒 Проверить хронологию", "Журнал посещений показывает: Павел всё время находился у входа. Максим заходил в служебное крыло незадолго до того, как пропажу заметили."),
            ("🗣 Поговорить с куратором", "Ирина подтверждает, что просила Максима подготовить защитный футляр для одного экспоната, но утверждает, что не давала разрешения выносить кубок."),
            ("📁 Изучить документы", "В рабочем журнале мастерской есть запись Максима: «Кубок принят на очистку». Запись сделана его почерком, но в музейный журнал перенос экспоната не внесли."),
        ],
    },
    "library": {
        "title": "Дело №002 — Тайна пропавшей рукописи",
        "intro": (
            "Из читального зала исчезла редкая рукопись. Сигнализация не срабатывала, "
            "а трое сотрудников уверяют, что не покидали свои рабочие места. "
            "Найдите несостыковку в их рассказах."
        ),
        "suspects": [
            ("librarian", "📚 Анна — библиотекарь"),
            ("student", "🎓 Кирилл — стажёр"),
            ("archivist", "🗂 Мария — архивариус"),
        ],
        "answer": "archivist",
        "clues": [
            ("🔍 Осмотреть читальный зал", "На столе осталась карточка заказа с пометкой «перенос в архив». Такие карточки заполняют только сотрудники архива."),
            ("🕒 Проверить хронологию", "Кирилл всё время помогал посетителям. Анна выдавала книги у стойки. В архив в этот промежуток заходила только Мария."),
            ("🗣 Поговорить со стажёром", "Кирилл рассказывает, что видел, как Мария несла закрытую папку. Он решил, что это обычные архивные документы."),
            ("📁 Изучить каталог", "В электронном каталоге рукопись отмечена как временно перемещённая в архив, но отметку добавили под учётной записью Марии."),
        ],
    },
    "gallery": {
        "title": "Дело №003 — Подмена в галерее",
        "intro": (
            "Перед открытием выставки выяснилось, что вместо оригинальной картины "
            "на стене висит качественная копия. Оригинал не повреждён, но его местонахождение неизвестно."
        ),
        "suspects": [
            ("director", "🎩 Виктор — директор"),
            ("artist", "🎨 Елена — художница"),
            ("assistant", "🖼 Артём — помощник выставки"),
        ],
        "answer": "assistant",
        "clues": [
            ("🔍 Осмотреть раму", "На задней стороне рамы есть свежая бумажная бирка с номером складского помещения."),
            ("🕒 Проверить хронологию", "Виктор был на встрече, Елена готовила каталог. Артём последним проверял зал перед закрытием."),
            ("🗣 Поговорить с художницей", "Елена говорит, что просила Артёма убрать оригинал в безопасное место из-за протечки возле стены, но ожидала, что он сообщит директору."),
            ("📁 Изучить журнал выставки", "В журнале склада есть запись о приёме оригинала. Её внёс Артём, но уведомление директору не отправил."),
        ],
    },
}


def _connect():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH, timeout=30)


def _init_db():
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS detective_games (
                id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created REAL NOT NULL
            )
        """)
        db.commit()


def _save(game_id, game):
    with _connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO detective_games (id, data, created) VALUES (?, ?, ?)",
            (game_id, json.dumps(game, ensure_ascii=False), game["created"]),
        )
        db.commit()


def _load(game_id):
    with _connect() as db:
        row = db.execute(
            "SELECT data, created FROM detective_games WHERE id = ?",
            (game_id,),
        ).fetchone()
        if not row:
            return None
        if time.time() - row[1] >= GAME_TTL:
            db.execute("DELETE FROM detective_games WHERE id = ?", (game_id,))
            db.commit()
            return None
        return json.loads(row[0])


def _delete(game_id):
    with _connect() as db:
        db.execute("DELETE FROM detective_games WHERE id = ?", (game_id,))
        db.commit()


def _name(user):
    return user.full_name or user.username or "Игрок"


def _game_keyboard(game_id, game, show_cancel=True):
    rows = []
    if game["status"] == "playing":
        if game.get("turn") == "accuse":
            rows.append([
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"det:suspect:{game_id}:{key}",
                )
                for key, label in CASES[game["case_id"]]["suspects"]
            ])
        else:
            for index, (label, _) in enumerate(CASES[game["case_id"]]["clues"]):
                if index not in game["found"]:
                    rows.append([InlineKeyboardButton(
                        text=label,
                        callback_data=f"det:clue:{game_id}:{index}",
                    )])
            if len(game["found"]) == len(CASES[game["case_id"]]["clues"]):
                rows.append([InlineKeyboardButton(
                    text="🧩 Выдвинуть общую версию",
                    callback_data=f"det:accuse:{game_id}",
                )])
    if show_cancel and game["status"] != "finished":
        rows.append([InlineKeyboardButton(
            text="✖️ Отменить расследование",
            callback_data=f"det:cancel:{game_id}",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _render(game):
    case = CASES[game["case_id"]]
    players = game["players"]
    names = game["names"]
    lines = [
        "🕵️ UGRAX GAMES — ДЕТЕКТИВ",
        "",
        case["title"],
        case["intro"],
        "",
        "👥 Напарники:",
    ]
    for uid in players:
        lines.append(f"• {names.get(str(uid), 'Игрок')}")
    lines.extend(["", f"📌 Найдено улик: {len(game['found'])}/{len(case['clues'])}"])
    if game["found"]:
        lines.extend(["", "📂 Собранные улики:"])
        for index in game["found"]:
            lines.append(f"• {case['clues'][index][1]}")
    if game.get("result") and game["status"] == "playing":
        lines.extend(["", game["result"]])
    if game["status"] == "waiting":
        lines.extend([
            "",
            "⏳ Ожидаем второго детектива.",
            "Отправь другу ссылку-приглашение ниже.",
        ])
    elif game["status"] == "finished":
        lines.extend(["", game.get("result", "🏁 Расследование завершено.")])
    elif game.get("turn") == "accuse":
        lines.extend([
            "",
            "🧩 Все улики собраны. Обсудите их и выберите, кто переместил экспонат.",
            "Решение принимается совместно — нажмите на общий вариант.",
        ])
    else:
        current = game["turn"]
        lines.extend([
            "",
            f"➡️ Сейчас ходит: {game['names'].get(str(current), 'напарник')}",
            "Выберите следующий шаг расследования.",
        ])
    return "\n".join(lines)


async def _refresh_panels(bot, game_id, game):
    text = _render(game)
    keyboard = _game_keyboard(game_id, game)
    for uid_text, message_id in list(game.get("panels", {}).items()):
        try:
            await bot.edit_message_text(
                chat_id=int(uid_text),
                message_id=int(message_id),
                text=text,
                reply_markup=keyboard,
            )
        except Exception as error:
            # Если сообщение нельзя отредактировать, отправляем новую панель.
            try:
                sent = await bot.send_message(
                    chat_id=int(uid_text),
                    text=text,
                    reply_markup=keyboard,
                )
                game["panels"][uid_text] = sent.message_id
            except Exception as send_error:
                print(f"Detective panel update failed for {uid_text}: {send_error}")
            else:
                print(f"Detective panel replaced for {uid_text}: {error}")
    _save(game_id, game)


async def _send_panels(bot, game_id, game):
    text = _render(game)
    keyboard = _game_keyboard(game_id, game)
    for uid in game["players"]:
        sent = await bot.send_message(
            chat_id=uid,
            text=text,
            reply_markup=keyboard,
        )
        game["panels"][str(uid)] = sent.message_id
    _save(game_id, game)


async def handle_detective_start(message: Message, game_id: str):
    if message.chat.type != "private":
        await message.answer("🕵️ Детектив работает только в личных сообщениях с ботом.")
        return
    game = _load(game_id)
    if not game or game["status"] != "waiting":
        await message.answer("⌛ Это приглашение уже недействительно.")
        return
    uid = message.from_user.id
    if uid == game["players"][0]:
        await message.answer("Ты уже создал это расследование. Отправь ссылку напарнику.")
        return
    if len(game["players"]) >= 2:
        await message.answer("В этом расследовании уже есть два детектива.")
        return

    game["players"].append(uid)
    game["names"][str(uid)] = _name(message.from_user)
    game["status"] = "playing"
    game["turn"] = game["players"][0]
    first_uid = game["players"][0]
    first_panel = game.get("panels", {}).get(str(first_uid))
    if first_panel:
        try:
            await _bot.edit_message_text(
                chat_id=first_uid,
                message_id=int(first_panel),
                text="🤝 Напарник присоединился! Открываю общую доску расследования.",
                reply_markup=None,
            )
        except Exception as error:
            print(f"Detective lobby update failed: {error}")
    await message.answer("🤝 Ты присоединился к расследованию! Сейчас открою общую доску дела.")
    await _send_panels(_bot, game_id, game)


_bot = None


def register_detective(dp, bot):
    global _bot
    _bot = bot
    _init_db()

    @dp.message(Command("detective"))
    async def detective_command(message: Message):
        if message.chat.type != "private":
            await message.answer("🕵️ Чтобы начать расследование, открой личный чат с @UGRAXGamesBot и напиши /detective.")
            return

        case_id = uuid.uuid4().hex[:8]
        case_key = list(CASES.keys())[int(time.time()) % len(CASES)]
        game = {
            "created": time.time(),
            "case_id": case_key,
            "players": [message.from_user.id],
            "names": {str(message.from_user.id): _name(message.from_user)},
            "panels": {},
            "found": [],
            "status": "waiting",
            "turn": None,
            "wrong_guesses": 0,
        }
        _save(case_id, game)
        invite_url = f"https://t.me/{BOT_USERNAME}?start=detective_{case_id}"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="📨 Пригласить напарника", url=invite_url)
        ], [
            InlineKeyboardButton(
                text="✖️ Отменить расследование",
                callback_data=f"det:cancel:{case_id}",
            )
        ]])
        sent = await message.answer(
            "🕵️ <b>Новое расследование создано!</b>\n\n"
            f"<b>{CASES[case_key]['title']}</b>\n"
            f"{CASES[case_key]['intro']}\n\n"
            "Пригласи одного друга по кнопке ниже. Когда он присоединится, "
            "вы получите общую доску расследования.\n\n"
            f"Ссылка для приглашения: {invite_url}",
            reply_markup=keyboard,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        game["panels"][str(message.from_user.id)] = sent.message_id
        _save(case_id, game)

    @dp.callback_query(F.data.startswith("det:"))
    async def detective_callback(call: CallbackQuery):
        parts = (call.data or "").split(":")
        if len(parts) < 3:
            await call.answer("Некорректное действие.", show_alert=True)
            return
        action = parts[1]
        game_id = parts[2]
        game = _load(game_id)
        if not game:
            await call.answer("⌛ Расследование уже недоступно.", show_alert=True)
            return
        uid = call.from_user.id
        if uid not in game["players"]:
            await call.answer("Ты не участвуешь в этом расследовании.", show_alert=True)
            return
        if game["status"] == "finished":
            await call.answer("Это расследование уже завершено.")
            return

        if action == "cancel":
            game["status"] = "finished"
            game["result"] = "✖️ Расследование отменено одним из участников."
            await _refresh_panels(bot, game_id, game)
            await call.answer("Расследование отменено.")
            _delete(game_id)
            return

        if game["status"] != "playing":
            await call.answer("Сначала дождитесь напарника.")
            return

        if game.get("turn") != uid and action not in ("accuse", "suspect"):
            await call.answer("Сейчас ходит твой напарник.", show_alert=True)
            return

        if action == "clue":
            try:
                index = int(parts[3])
            except (ValueError, IndexError):
                await call.answer("Не удалось прочитать улику.", show_alert=True)
                return
            clues = CASES[game["case_id"]]["clues"]
            if index < 0 or index >= len(clues) or index in game["found"]:
                await call.answer("Эта улика уже изучена.")
                return
            game["found"].append(index)
            game["turn"] = game["players"][1] if uid == game["players"][0] else game["players"][0]
            _save(game_id, game)
            await call.answer("Новая улика добавлена!")
            await _refresh_panels(bot, game_id, game)
            return

        if action == "accuse":
            if len(game["found"]) != len(CASES[game["case_id"]]["clues"]):
                await call.answer("Сначала соберите все улики.")
                return
            game["turn"] = "accuse"
            _save(game_id, game)
            await call.answer("Выберите подозреваемого.")
            await _refresh_panels(bot, game_id, game)
            return

        if action == "suspect":
            if game.get("turn") != "accuse":
                await call.answer("Сначала соберите все улики.")
                return
            suspect_id = parts[3] if len(parts) > 3 else ""
            case = CASES[game["case_id"]]
            suspect = next((item for item in case["suspects"] if item[0] == suspect_id), None)
            if not suspect:
                await call.answer("Неизвестный подозреваемый.", show_alert=True)
                return
            if suspect_id == case["answer"]:
                game["status"] = "finished"
                game["result"] = (
                    f"🏆 Дело раскрыто! Вы правильно определили: {suspect[1]}.\n"
                    "Вы действовали как настоящая команда детективов!"
                )
            else:
                game["wrong_guesses"] += 1
                game["turn"] = game["players"][1] if uid == game["players"][0] else game["players"][0]
                game["result"] = (
                    f"❌ Версия про {suspect[1]} не подтвердилась. "
                    "Обсудите улики ещё раз и попробуйте вместе."
                )
            _save(game_id, game)
            await call.answer("Версия проверена.")
            await _refresh_panels(bot, game_id, game)
            return

        await call.answer("Неизвестное действие.", show_alert=True)
