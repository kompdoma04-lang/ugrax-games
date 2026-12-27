import os
import re
import sqlite3
import time
import uuid

from aiogram import F
from aiogram.types import InlineQuery, InlineQueryResultArticle, InputTextMessageContent, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.exceptions import TelegramBadRequest

DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")
TTL = 3 * 60 * 60

ACTIONS = {
    "обнять": "🫂 Обнять",
    "дать пять": "✋ Дать пять",
    "подмигнуть": "😉 Подмигнуть",
    "похвалить": "⭐ Сделать комплимент",
    "рассмешить": "😂 Рассмешить",
    "станцевать": "🕺 Станцевать",
    "спеть": "🎤 Спеть песню",
    "поклониться": "🙇 Поклониться",
    "пожать руку": "🤝 Пожать руку",
    "передать привет": "👋 Передать привет",
    "назвать легендой": "🏆 Назвать легендой",
    "назвать клоуном": "🤡 Назвать клоуном",
    "вызвать на дуэль": "⚔️ Вызвать на дуэль",
    "устроить баттл": "🎤 Устроить баттл",
    "подарить корону": "👑 Подарить корону",
    "подарить цветок": "🌹 Подарить цветок",
    "пригласить на прогулку": "🚶 Пригласить на прогулку",
    "пожелать удачи": "🍀 Пожелать удачи",
    "пожелать спокойной ночи": "🌙 Пожелать спокойной ночи",
    "пожелать доброго утра": "☀️ Пожелать доброго утра",
    "отправить мем": "🤣 Отправить мем",
    "показать свой лучший смайл": "😎 Показать лучший смайл",
    "рассказать анекдот": "🎭 Рассказать анекдот",
    "изобразить робота": "🤖 Изобразить робота",
    "изобразить пингвина": "🐧 Изобразить пингвина",
    "сказать спасибо": "💛 Сказать спасибо",
    "извиниться": "🙏 Извиниться",
    "признать победителем": "🥇 Признать победителем",
    "передать виртуальный торт": "🎂 Передать виртуальный торт",
    "похлопать": "👏 Похлопать",
    "кинуть воздушный поцелуй": "😘 Кинуть воздушный поцелуй",
    "шлепнуть": "😄 Шутливо хлопнуть по плечу",
    "шлепнуть по плечу": "😄 Шутливо хлопнуть по плечу",
    "пощекотать": "🤣 Пощекотать",
    "устроить подушечный бой": "🛏️ Устроить подушечный бой",
    "сделать реверанс": "💃 Сделать реверанс",
    "передать воображаемый кубок": "🏆 Передать воображаемый кубок",
}

def _connect():
    return sqlite3.connect(DB_PATH, timeout=30)

def init_podkat_db():
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS action_requests (
                id TEXT PRIMARY KEY,
                sender_id INTEGER NOT NULL,
                sender_username TEXT NOT NULL,
                target_username TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created REAL NOT NULL
            )
        """)
        db.execute("DELETE FROM action_requests WHERE created < ?", (time.time() - TTL,))
        db.commit()

def _keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Принять", callback_data=f"act:yes:{gid}"),
        InlineKeyboardButton(text="❌ Отказать", callback_data=f"act:no:{gid}"),
    ]])

def _article(gid, title, description, text, keyboard=None):
    return InlineQueryResultArticle(
        id=gid,
        title=title,
        description=description,
        input_message_content=InputTextMessageContent(message_text=text),
        reply_markup=keyboard,
    )

def _parse_query(raw):
    parts = raw.strip().split()
    if not parts:
        return None
    target = next((p[1:] for p in parts if p.startswith("@") and len(p) > 1), None)
    if not target:
        return None
    target = target.lower()
    if not re.fullmatch(r"[a-z0-9_]{5,32}", target):
        return None
    action_words = [p for p in parts if not p.startswith("@")]
    if action_words and action_words[0].lower() in ("действие", "действия"):
        action_words = action_words[1:]
    return target, " ".join(action_words).lower().strip()

async def get_inline_results(query: InlineQuery):
    raw = query.query.strip()
    if not raw:
        return None
    parsed = _parse_query(raw)
    if not parsed:
        return None
    target, action_key = parsed
    sender = query.from_user
    sender_username = (sender.username or "").lower()

    if not sender_username:
        return [_article("act_no_username", "⚠️ Нужен username", "Установи username в Telegram",
            "Чтобы отправлять действия, сначала установи себе username в настройках Telegram.")]
    if target == sender_username:
        return [_article("act_self", "🤔 Самому себе?", "Выбери другого пользователя",
            "Нельзя отправить действие самому себе 😄")]
    if not action_key:
        return [_article("act_help", "🎭 Список действий", "Например: обнять, дать пять, рассмешить",
            "Формат: @UGRAXGamesBot обнять @username\n\n"
            "Можно также: @UGRAXGamesBot действие @username обнять\n\n"
            "Действия: " + ", ".join(ACTIONS.keys()))]
    if action_key not in ACTIONS:
        return [_article("act_unknown", "❓ Неизвестное действие", "Проверь написание",
            "Такого действия нет. Напиши @UGRAXGamesBot действие @username, чтобы увидеть список.")]

    gid = uuid.uuid4().hex[:10]
    now = time.time()
    with _connect() as db:
        db.execute(
            """INSERT INTO action_requests
            (id, sender_id, sender_username, target_username, action, status, created)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (gid, sender.id, sender_username, target, ACTIONS[action_key], now),
        )
        db.commit()

    text = (
        "🎭 Вызов на действие!\n\n"
        f"👤 Отправитель: @{sender_username}\n"
        f"🎯 Получатель: @{target}\n\n"
        f"✨ Действие: {ACTIONS[action_key]}\n\n"
        "Получатель может принять или отказаться. Решение — только за ним."
    )
    return [_article(f"act_{gid}", "🎭 " + ACTIONS[action_key],
        f"Для @{target} · от @{sender_username}", text, _keyboard(gid))]

async def action_callback(call: CallbackQuery):
    parts = (call.data or "").split(":")
    if len(parts) != 3 or parts[1] not in ("yes", "no"):
        await call.answer("Некорректная кнопка.", show_alert=True)
        return
    _, choice, gid = parts
    username = (call.from_user.username or "").lower()

    with _connect() as db:
        row = db.execute(
            "SELECT sender_username, target_username, action, status, created FROM action_requests WHERE id = ?",
            (gid,),
        ).fetchone()
        if not row:
            await call.answer("Этот вызов уже недоступен.", show_alert=True)
            return
        sender_username, target, action, status, created = row
        if time.time() - created > TTL:
            db.execute("DELETE FROM action_requests WHERE id = ?", (gid,))
            db.commit()
            await call.answer("Срок действия вызова истёк.", show_alert=True)
            return
        if username != target:
            await call.answer("Ответить может только указанный получатель.", show_alert=True)
            return
        if status != "pending":
            await call.answer("На этот вызов уже ответили.", show_alert=True)
            return
        new_status = "accepted" if choice == "yes" else "declined"
        cursor = db.execute(
            "UPDATE action_requests SET status = ? WHERE id = ? AND status = 'pending'",
            (new_status, gid),
        )
        db.commit()
        if cursor.rowcount != 1:
            await call.answer("На этот вызов уже ответили.", show_alert=True)
            return

    if choice == "yes":
        text = (
            "✅ Действие принято!\n\n"
            f"👤 @{sender_username} предложил действие пользователю @{target}.\n"
            f"✨ {action}\n\n🎉 @{target} согласился!"
        )
        await call.answer("Принято! 🎉")
    else:
        text = (
            "❌ От действия отказались.\n\n"
            f"👤 Предложение от @{sender_username} для @{target}.\n"
            f"✨ {action}\n\n"
            f"@{target} отказался. Ничего страшного — решение уважаем."
        )
        await call.answer("Отказ отправлен.")

    if call.inline_message_id:
        try:
            await call.bot.edit_message_text(
                inline_message_id=call.inline_message_id,
                text=text,
                reply_markup=None,
            )
        except TelegramBadRequest as error:
            if "message is not modified" not in str(error).lower():
                print(f"Action edit error: {error}")

def register_podkat(dp):
    init_podkat_db()
    dp.callback_query.register(action_callback, F.data.startswith("act:"))
