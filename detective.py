import base64
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from aiogram import F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile, WebAppInfo

# Set DETECTIVE_DATABASE_URL to Render's Internal Database URL to use PostgreSQL.
# SQLite remains a local fallback for development.
DATABASE_URL = os.getenv("DETECTIVE_DATABASE_URL", "").strip()
DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")
GAME_TTL = 7 * 24 * 60 * 60
BOT_USERNAME = os.getenv("BOT_USERNAME", "UGRAXGamesBot")
WEB_APP_BASE_URL = (os.getenv("WEBHOOK_BASE_URL") or "https://ugrax-games.onrender.com").rstrip("/")

CASES = {
    "museum": {
        "title": "ДЕЛО №001 · ПРОПАВШИЙ КУБОК",
        "difficulty": "Лёгкое · 10–15 минут",
        "intro": (
            "За час до закрытия из музейного зала исчез старинный серебряный кубок. "
            "Витрина цела, сигнализация не срабатывала, а двери всё время были под наблюдением. "
            "Трое сотрудников дают показания, но в их рассказах есть противоречия."
        ),
        "objective": "Установить, кто переместил кубок и почему это сделали без записи в журнале.",
        "suspects": [
            ("curator", "Ирина · куратор", "Отвечала за экспозицию. Говорит, что весь вечер была в кабинете."),
            ("guard", "Павел · охранник", "Следил за главным входом. Утверждает, что из зала никто не выходил."),
            ("restorer", "Максим · реставратор", "Готовил защитный футляр. Сказал, что не подходил к витрине."),
        ],
        "answer": "restorer",
        "solution": (
            "Максим переместил кубок в мастерскую для очистки. Он получил устную просьбу подготовить футляр, "
            "но не оформил перенос в журнале и не сообщил куратору, что уже забрал экспонат."
        ),
        "clues": [
            ("🔍 Осмотреть витрину", "Замок не повреждён. На бархатной подкладке осталась золотистая пыль — такая же используется в реставрационной мастерской."),
            ("🕒 Восстановить хронологию", "Журнал показывает, что Павел всё время находился у входа. Максим заходил в служебное крыло незадолго до обнаружения пропажи."),
            ("🗣 Допросить куратора", "Ирина подтверждает, что просила Максима подготовить защитный футляр, но не давала разрешения переносить кубок."),
            ("📁 Изучить рабочий журнал", "В журнале мастерской есть запись Максима: «Кубок принят на очистку». Запись сделана его почерком, но в музейном журнале переноса нет."),
        ],
    },
    "library": {
        "title": "ДЕЛО №002 · ТАЙНА РУКОПИСИ",
        "difficulty": "Среднее · 15–20 минут",
        "intro": (
            "Из закрытого читального зала исчезла редкая рукопись. Сигнализация не срабатывала, "
            "окна были заперты, а сотрудники уверяют, что не покидали свои места. "
            "На столе осталась карточка заказа с необычной отметкой."
        ),
        "objective": "Выяснить, кто переместил рукопись и почему электронный каталог хранит неверную запись.",
        "suspects": [
            ("librarian", "Анна · библиотекарь", "Выдавала книги у стойки. Говорит, что не заходила в архив."),
            ("student", "Кирилл · стажёр", "Помогал посетителям. Видел закрытую папку, но не знает, что было внутри."),
            ("archivist", "Мария · архивариус", "Имеет доступ к хранилищу. Утверждает, что в тот день не брала редкие материалы."),
        ],
        "answer": "archivist",
        "solution": (
            "Мария перенесла рукопись в архив из-за ошибки в условиях хранения, но забыла зарегистрировать "
            "перемещение в общем журнале. Электронную отметку она добавила позже."
        ),
        "clues": [
            ("🔍 Осмотреть читальный зал", "На столе осталась карточка заказа с отметкой «перенос в архив». Такие карточки оформляют только сотрудники архива."),
            ("🕒 Сверить расписание", "Кирилл помогал посетителям, Анна работала у стойки. В архив в этот промежуток заходила только Мария."),
            ("🗣 Поговорить со стажёром", "Кирилл видел, как Мария несла закрытую папку. Он решил, что это обычные архивные документы."),
            ("📚 Проверить электронный каталог", "Рукопись отмечена как временно перемещённая. Изменение внесено под учётной записью Марии уже после закрытия читального зала."),
        ],
    },
    "gallery": {
        "title": "ДЕЛО №003 · ПОДМЕНА В ГАЛЕРЕЕ",
        "difficulty": "Сложное · 20–25 минут",
        "intro": (
            "Перед открытием выставки куратор заметил, что на стене висит копия картины. "
            "Оригинал не повреждён, но его местонахождение неизвестно. "
            "В журнале выставки есть пропуск, а на раме — свежая бирка."
        ),
        "objective": "Найти, кто снял оригинал, куда его перенесли и что пытался скрыть.",
        "suspects": [
            ("director", "Виктор · директор", "Был на встрече с организаторами. Имеет доступ к запасным помещениям."),
            ("artist", "Елена · художница", "Готовила каталог. Просила временно убрать картину из-за ремонта стены."),
            ("assistant", "Артём · помощник выставки", "Последним проверял зал. Говорит, что только закрывал двери."),
        ],
        "answer": "assistant",
        "solution": (
            "Артём снял оригинал по просьбе Елены, чтобы защитить его от протечки возле стены. "
            "Он поместил картину в складское помещение, но не сообщил директору и не внёс запись в журнал."
        ),
        "clues": [
            ("🖼 Осмотреть раму", "На обратной стороне рамы закреплена свежая бумажная бирка с номером складского помещения."),
            ("🕒 Проверить расписание", "Виктор был на встрече, Елена готовила каталог. Артём последним проверял зал перед закрытием."),
            ("🗣 Поговорить с художницей", "Елена просила убрать оригинал в безопасное место из-за протечки, но ожидала, что Артём сообщит директору."),
            ("📋 Изучить журнал выставки", "В журнале склада есть запись о приёме оригинала. Её внёс Артём, но уведомление директору не отправил."),
        ],
    },
}



def _cover_file():
    source = Path(__file__).with_name("detective_cover.jpg.b64")
    target = Path("/tmp/ugrax_games_detective_cover.jpg")
    try:
        if not target.exists():
            target.write_bytes(base64.b64decode(source.read_text(encoding="ascii")))
        return FSInputFile(str(target))
    except Exception as error:
        print(f"Detective cover unavailable: {error}")
        return None

def _connect():
    if DATABASE_URL:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("Установи psycopg[binary] для PostgreSQL") from exc
        return psycopg.connect(DATABASE_URL)
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH, timeout=30)


def _init_db():
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS detective_games (
                id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created DOUBLE PRECISION NOT NULL
            )
        """)
        db.commit()


def _save(game_id, game):
    placeholder = "%s" if DATABASE_URL else "?"
    with _connect() as db:
        db.execute(
            f"INSERT INTO detective_games (id, data, created) VALUES ({placeholder}, {placeholder}, {placeholder}) "
            f"ON CONFLICT(id) DO UPDATE SET data = excluded.data, created = excluded.created",
            (game_id, json.dumps(game, ensure_ascii=False), game["created"]),
        )
        db.commit()


def _load(game_id):
    placeholder = "%s" if DATABASE_URL else "?"
    with _connect() as db:
        row = db.execute(
            f"SELECT data, created FROM detective_games WHERE id = {placeholder}",
            (game_id,),
        ).fetchone()
        if not row:
            return None
        if time.time() - row[1] >= GAME_TTL:
            db.execute(f"DELETE FROM detective_games WHERE id = {placeholder}", (game_id,))
            db.commit()
            return None
        return json.loads(row[0])


def _delete(game_id):
    placeholder = "%s" if DATABASE_URL else "?"
    with _connect() as db:
        db.execute(f"DELETE FROM detective_games WHERE id = {placeholder}", (game_id,))
        db.commit()


def _name(user):
    return user.full_name or user.username or "Детектив"


def _progress(found, total):
    filled = int((found / total) * 10) if total else 0
    return "▰" * filled + "▱" * (10 - filled)


def _case_keyboard():
    rows = []
    for key, case in CASES.items():
        rows.append([InlineKeyboardButton(
            text=f"🗂 {case['title'].split('·')[-1].strip()} · {case['difficulty'].split('·')[0].strip()}",
            callback_data=f"det:new:{key}",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _game_keyboard(game_id, game):
    rows = []
    if game["status"] == "waiting":
        invite_url = f"https://t.me/{BOT_USERNAME}?start=detective_{game_id}"
        share_url = (
            "https://t.me/share/url?url="
            + quote(invite_url, safe="")
            + "&text="
            + quote("🕵️ Присоединяйся к моему расследованию в UGRAX Games!", safe="")
        )
        rows.append([InlineKeyboardButton(
            text="📨 Пригласить напарника",
            url=share_url,
        )])
    elif game["status"] == "playing":
        rows.append([InlineKeyboardButton(
            text="🎮 Открыть 3D-игру",
            web_app=WebAppInfo(url=f"{WEB_APP_BASE_URL}/detective3d?game={game_id}"),
        )])
        if game.get("phase") == "vote":
            proposal = game.get("proposal")
            case = CASES[game["case_id"]]
            if proposal:
                suspect = next((s for s in case["suspects"] if s[0] == proposal["suspect"]), None)
                label = suspect[1] if suspect else "подозреваемый"
                rows.append([InlineKeyboardButton(
                    text=f"🤝 Подтвердить: {label}",
                    callback_data=f"det:confirm:{game_id}",
                )])
                rows.append([InlineKeyboardButton(
                    text="🔄 Изменить версию",
                    callback_data=f"det:change:{game_id}",
                )])
            else:
                for suspect_id, label, _ in case["suspects"]:
                    rows.append([InlineKeyboardButton(
                        text=f"🧩 {label}",
                        callback_data=f"det:suspect:{game_id}:{suspect_id}",
                    )])
        else:
            for index, (label, _) in enumerate(CASES[game["case_id"]]["clues"]):
                if index not in game["found"]:
                    rows.append([InlineKeyboardButton(
                        text=label,
                        callback_data=f"det:clue:{game_id}:{index}",
                    )])
            if len(game["found"]) == len(CASES[game["case_id"]]["clues"]):
                rows.append([InlineKeyboardButton(
                    text="⚖️ Обсудить и выдвинуть версию",
                    callback_data=f"det:vote:{game_id}",
                )])
    elif game["status"] == "finished":
        rows.append([InlineKeyboardButton(
            text="🕵️ Начать новое дело",
            callback_data=f"det:menu:{game_id}",
        )])
    if game["status"] != "finished":
        rows.append([InlineKeyboardButton(
            text="✖️ Завершить расследование",
            callback_data=f"det:cancel:{game_id}",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _render(game):
    case = CASES[game["case_id"]]
    players = game["players"]
    names = game["names"]
    total = len(case["clues"])
    found = len(game["found"])
    lines = [
        "━━━━━━━━━━━━━━━━━━━━",
        "🕵️  UGRAX GAMES  /  CASE FILE",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        case["title"],
        case["difficulty"],
        "",
        "📍 ОБСТОЯТЕЛЬСТВА ДЕЛА",
        case["intro"],
        "",
        "🎯 ВАША ЗАДАЧА",
        case["objective"],
        "",
        "👥 ДЕТЕКТИВНОЕ БЮРО",
    ]
    for uid in players:
        lines.append(f"• {names.get(str(uid), 'Напарник')}")
    lines.extend([
        "",
        f"📂 УЛИКИ  {found}/{total}",
        _progress(found, total),
    ])
    if found:
        lines.extend(["", "ДОБЫТЫЕ СВЕДЕНИЯ"])
        for index in game["found"]:
            lines.append(f"• {case['clues'][index][1]}")
    if game.get("result") and game["status"] == "playing":
        lines.extend(["", game["result"]])
    if game["status"] == "waiting":
        lines.extend(["", "⏳ ОЖИДАНИЕ НАПАРНИКА", "Отправьте приглашение второму игроку."])
    elif game["status"] == "finished":
        lines.extend(["", "━━━━━━━━━━━━━━━━━━━━", game.get("result", "Дело закрыто.")])
        if game.get("solution"):
            lines.extend(["", "🗝 РАЗГАДКА", game["solution"]])
        lines.extend(["", "Чтобы начать новое дело, нажмите кнопку ниже."])
    elif game.get("phase") == "vote":
        proposal = game.get("proposal")
        lines.extend(["", "⚖️ СОВЕЩАНИЕ ДЕТЕКТИВОВ"])
        if proposal:
            suspect = next((s for s in case["suspects"] if s[0] == proposal["suspect"]), None)
            label = suspect[1] if suspect else "подозреваемый"
            proposer = names.get(str(proposal["by"]), "Напарник")
            lines.append(f"Версия напарника: {label}.")
            lines.append(f"Предложил: {proposer}. Второй детектив должен подтвердить или изменить версию.")
        else:
            lines.append("Все улики собраны. Выберите подозреваемого, а напарник подтвердит общую версию.")
    else:
        current = game["turn"]
        lines.extend([
            "",
            "🔎 СЛЕДУЮЩИЙ ШАГ",
            f"Ход детектива: {names.get(str(current), 'Напарник')}",
            "Выберите действие. После него ход перейдёт напарнику.",
        ])
    lines.append("")
    lines.append("━━━━━━━━━━━━━━━━━━━━")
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


async def _send_lobby(message, case_id, case_key, user):
    game = {
        "created": time.time(),
        "case_id": case_key,
        "players": [user.id],
        "names": {str(user.id): _name(user)},
        "panels": {},
        "found": [],
        "status": "waiting",
        "phase": "investigate",
        "turn": None,
        "proposal": None,
        "wrong_guesses": 0,
    }
    _save(case_id, game)
    invite_url = f"https://t.me/{BOT_USERNAME}?start=detective_{case_id}"
    sent = await message.answer(
        _render(game),
        reply_markup=_game_keyboard(case_id, game),
        disable_web_page_preview=True,
    )
    game["panels"][str(user.id)] = sent.message_id
    _save(case_id, game)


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
                text=_render(game),
                reply_markup=_game_keyboard(game_id, game),
            )
        except Exception as error:
            print(f"Detective lobby update failed: {error}")
    sent = await message.answer(
        _render(game),
        reply_markup=_game_keyboard(game_id, game),
    )
    game["panels"][str(uid)] = sent.message_id
    _save(game_id, game)


_bot = None


def register_detective(dp, bot):
    global _bot
    _bot = bot
    _init_db()

    @dp.message(Command("detective"))
    async def detective_command(message: Message):
        if message.chat.type != "private":
            await message.answer("🕵️ Открой личный чат с @UGRAXGamesBot и напиши /detective.")
            return
        caption = (
            "🕵️ ДОБРО ПОЖАЛОВАТЬ В ДЕТЕКТИВНОЕ БЮРО\n\n"
            "Выберите одно из трёх дел. Собирайте улики по очереди, "
            "обсуждайте версии и вместе подтверждайте разгадку."
        )
        cover = _cover_file()
        if cover:
            try:
                await message.answer_photo(
                    photo=cover,
                    caption=caption,
                    reply_markup=_case_keyboard(),
                )
                return
            except Exception as error:
                print(f"Detective cover send failed, using text menu: {error}")
        await message.answer(caption, reply_markup=_case_keyboard())

    @dp.callback_query(F.data.startswith("det:"))
    async def detective_callback(call: CallbackQuery):
        parts = (call.data or "").split(":")
        if len(parts) < 3:
            await call.answer("Некорректное действие.", show_alert=True)
            return
        action = parts[1]
        game_id = parts[2]
        uid = call.from_user.id

        if action == "new":
            if call.message.chat.type != "private":
                await call.answer("Открой личный чат с ботом.", show_alert=True)
                return
            case_key = game_id
            if case_key not in CASES:
                await call.answer("Это дело больше недоступно.", show_alert=True)
                return
            await call.message.edit_reply_markup(reply_markup=None)
            new_id = uuid.uuid4().hex[:8]
            await _send_lobby(call.message, new_id, case_key, call.from_user)
            await call.answer("Дело открыто. Приглашай напарника!")
            return

        if action == "menu":
            if call.message.chat.type == "private":
                await call.message.answer(
                    "🕵️ Выберите новое дело:",
                    reply_markup=_case_keyboard(),
                )
            await call.answer()
            return

        game = _load(game_id)
        if not game:
            await call.answer("⌛ Расследование уже недоступно.", show_alert=True)
            return
        if uid not in game["players"]:
            await call.answer("Ты не участвуешь в этом расследовании.", show_alert=True)
            return
        if game["status"] == "finished":
            await call.answer("Это расследование уже завершено.")
            return

        if action == "cancel":
            game["status"] = "finished"
            game["result"] = "✖️ Расследование завершено по решению одного из детективов."
            game["solution"] = CASES[game["case_id"]]["solution"]
            await _refresh_panels(bot, game_id, game)
            await call.answer("Расследование завершено.")
            return

        if game["status"] != "playing":
            await call.answer("Сначала дождитесь напарника.")
            return

        if action == "clue":
            if game.get("phase") != "investigate" or game.get("turn") != uid:
                await call.answer("Сейчас ход другого детектива.", show_alert=True)
                return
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
            if len(game["found"]) == len(clues):
                game["phase"] = "vote"
                game["proposal"] = None
            else:
                game["turn"] = game["players"][1] if uid == game["players"][0] else game["players"][0]
            _save(game_id, game)
            await call.answer("Улика добавлена в общее досье.")
            await _refresh_panels(bot, game_id, game)
            return

        if action == "vote":
            if len(game["found"]) != len(CASES[game["case_id"]]["clues"]):
                await call.answer("Сначала соберите все улики.")
                return
            game["phase"] = "vote"
            game["proposal"] = None
            _save(game_id, game)
            await _refresh_panels(bot, game_id, game)
            await call.answer("Обсудите улики и выберите версию.")
            return

        if action == "suspect":
            if game.get("phase") != "vote":
                await call.answer("Сначала завершите сбор улик.")
                return
            if game.get("proposal"):
                await call.answer("Сначала напарник должен подтвердить или изменить версию.")
                return
            suspect_id = parts[3] if len(parts) > 3 else ""
            case = CASES[game["case_id"]]
            suspect = next((item for item in case["suspects"] if item[0] == suspect_id), None)
            if not suspect:
                await call.answer("Неизвестный подозреваемый.", show_alert=True)
                return
            game["proposal"] = {"suspect": suspect_id, "by": uid}
            _save(game_id, game)
            await _refresh_panels(bot, game_id, game)
            await call.answer("Версия предложена. Ждём подтверждения напарника.")
            return

        if action == "change":
            proposal = game.get("proposal")
            if not proposal:
                await call.answer("Сначала выберите подозреваемого.")
                return
            if uid == proposal["by"]:
                await call.answer("Подтвердить версию должен напарник.", show_alert=True)
                return
            game["proposal"] = None
            _save(game_id, game)
            await _refresh_panels(bot, game_id, game)
            await call.answer("Выберите другого подозреваемого.")
            return

        if action == "confirm":
            proposal = game.get("proposal")
            if not proposal:
                await call.answer("Сначала предложите версию.")
                return
            if uid == proposal["by"]:
                await call.answer("Подтвердить версию должен второй детектив.", show_alert=True)
                return
            case = CASES[game["case_id"]]
            suspect_id = proposal["suspect"]
            suspect = next((item for item in case["suspects"] if item[0] == suspect_id), None)
            if suspect_id == case["answer"]:
                game["status"] = "finished"
                game["result"] = (
                    f"🏆 ДЕЛО РАСКРЫТО!\nВы вместе определили: {suspect[1]}. "
                    "Отличная работа детективного бюро!"
                )
                game["solution"] = case["solution"]
            else:
                game["wrong_guesses"] += 1
                game["proposal"] = None
                if game["wrong_guesses"] >= 3:
                    game["status"] = "finished"
                    game["result"] = (
                        f"🗃 ДЕЛО ОСТАЛОСЬ НЕРАСКРЫТЫМ.\n"
                        f"Ваша версия про {suspect[1]} не подтвердилась. "
                        "Лимит из трёх совместных версий исчерпан."
                    )
                    game["solution"] = case["solution"]
                else:
                    game["phase"] = "vote"
                    game["result"] = (
                        f"❌ Версия про {suspect[1]} не подтвердилась. "
                        f"Осталось попыток: {3 - game['wrong_guesses']}."
                    )
            _save(game_id, game)
            await _refresh_panels(bot, game_id, game)
            await call.answer("Общая версия проверена.")
            return

        await call.answer("Неизвестное действие.", show_alert=True)
