import os
import random
import sqlite3
from datetime import datetime, timezone

from aiogram import F
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
)

DB_PATH = os.getenv("BOX_DB_PATH", "boxes.db")

# Оригинальные короткие шутки с мягким чёрным юмором.
JOKES = [
    "Призрак пришёл на собеседование. Его не взяли: сказали, что у него слишком большой пробел в опыте.",
    "На кладбище идеальная тишина. Наконец-то соседи, которые не сверлят в выходные.",
    "Скелет пошёл к психологу. Тот спросил: «Что вас беспокоит?» — «Да, собственно, всё. Я весь на нервах… которых у меня нет».",
    "У мрачного жнеца ужасный график: работа сама находит его.",
    "Вампир открыл стоматологию. Клиенты жалуются, что врач слишком буквально понимает фразу «удалить зуб».",
    "В аду ввели электронную очередь. Теперь даже вечность проходит в ожидании.",
    "Привидение не смогло снять квартиру: хозяин сказал, что жильцы и так уже есть.",
    "Скелет не любит спорить. Ему нечего противопоставить — одни кости.",
    "На кладбище поставили Wi-Fi. Теперь даже там можно лежать онлайн.",
    "Мой будильник такой жестокий, что даже призраки вздрагивают.",
    "У зомби спросили, как дела. Он ответил: «Потихоньку оживаю».",
    "У смерти спросили, есть ли у неё выходные. Она ответила: «Я работаю до последнего».",
    "Призрак устроился в театр. Наконец-то роль, где можно просто появиться и всех напугать.",
    "Вампир опоздал на ужин. Сказал, что попал в пробку — из людей.",
    "Скелет завёл блог о фитнесе. Контент буквально состоит из костей.",
    "В аду жарко, но хотя бы отопление включают без заявок.",
    "У привидения спросили, почему оно не платит за коммуналку. Оно ответило: «Я тут вообще прозрачно живу».",
    "Мрачный жнец завёл календарь. Все встречи у него почему-то без даты окончания.",
    "На кладбище открыли библиотеку. Книги там читают до последней страницы.",
    "Призрак не любит понедельники: опять надо выходить из себя.",
    "Скелет пришёл на вечеринку без приглашения. Сказал, что он свой — буквально кожа да кости.",
    "Вампир стал вегетарианцем. Теперь он пьёт только свекольный сок и делает вид, что всё нормально.",
    "В аду появился отдел кадров. Там ищут людей с горящими дедлайнами.",
    "Призрак пожаловался на одиночество. Ему ответили: «Не переживай, ты просто не в своей тарелке».",
    "Скелет не прошёл фейс-контроль. Сказали, что лица недостаточно.",
    "У гробовщика спросили, доволен ли он работой. Он сказал: «Клиенты обычно не жалуются».",
    "Вампир купил зеркало. Теперь у него наконец-то есть отражение в обществе.",
    "На кладбище провели день открытых дверей. Посетители оценили вечную парковку.",
    "Призрак провалил экзамен по физике: никак не мог собраться с материей.",
    "Смерть решила взять отпуск. Но дела сами себя не похоронят."
]


def _get_daily_joke(user_id: int) -> str:
    day = datetime.now(timezone.utc).date().isoformat()
    with sqlite3.connect(DB_PATH, timeout=30) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS daily_jokes (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                joke TEXT NOT NULL,
                PRIMARY KEY (user_id, day)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS daily_joke_recent (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                joke TEXT NOT NULL
            )
        """)

        # Блокируем параллельный выбор, чтобы два человека не получили
        # одну и ту же шутку подряд из-за одновременного нажатия.
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM daily_jokes WHERE day < ?", (day,))

        existing = db.execute(
            "SELECT joke FROM daily_jokes WHERE user_id = ? AND day = ?",
            (user_id, day),
        ).fetchone()
        if existing:
            db.commit()
            return existing[0]

        recent = {
            row[0] for row in db.execute(
                "SELECT joke FROM daily_joke_recent ORDER BY id DESC LIMIT 10"
            ).fetchall()
        }
        available = [joke for joke in JOKES if joke not in recent]
        if not available:
            available = JOKES[:]

        joke = random.SystemRandom().choice(available)
        db.execute(
            "INSERT INTO daily_jokes (user_id, day, joke) VALUES (?, ?, ?)",
            (user_id, day, joke),
        )
        db.execute(
            "INSERT INTO daily_joke_recent (joke) VALUES (?)",
            (joke,),
        )
        db.execute("""
            DELETE FROM daily_joke_recent
            WHERE id NOT IN (
                SELECT id FROM daily_joke_recent ORDER BY id DESC LIMIT 10
            )
        """)
        db.commit()

    return joke

def register_daily_joke(dp):
    @dp.inline_query(
        F.query.lower().in_({
            "шутка",
            "шутка дня",
            "чёрная шутка",
            "черная шутка",
            "black joke",
            "joke of the day",
        })
    )
    async def daily_joke_inline(query: InlineQuery):
        result = InlineQueryResultArticle(
            id="daily_joke",
            title="💀 Шутка дня",
            description="Одна короткая шутка на человека в день",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "💀 ШУТКА ДНЯ\n\n"
                    "Нажми кнопку — получишь свою шутку.\n"
                    "Она будет доступна только тебе по дневному выбору."
                )
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="💀 Получить шутку",
                    callback_data="dj:reveal",
                )
            ]]),
        )
        await query.answer([result], cache_time=0, is_personal=True)

    @dp.callback_query(F.data == "dj:reveal")
    async def daily_joke_reveal(call: CallbackQuery):
        try:
            joke = _get_daily_joke(call.from_user.id)
        except Exception as error:
            print(f"Daily joke error: {error}")
            await call.answer("Не удалось получить шутку. Попробуй ещё раз.")
            return

        result_text = f"💀 ШУТКА ДНЯ\n\n{joke}"
        try:
            if call.inline_message_id:
                await call.bot.edit_message_text(
                    text=result_text,
                    inline_message_id=call.inline_message_id,
                )
            elif call.message:
                await call.message.edit_text(result_text)
            await call.answer()
        except Exception as error:
            print(f"Daily joke edit error: {error}")
            await call.answer("Не удалось обновить сообщение. Попробуй ещё раз.")
