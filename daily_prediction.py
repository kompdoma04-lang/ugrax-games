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

PREDICTIONS = (
    "Сегодня хороший день, чтобы попробовать то, что давно откладывал.",
    "Неожиданное сообщение может поднять тебе настроение.",
    "Сегодня небольшая идея может оказаться очень удачной.",
    "Не торопись с выводами — скоро появится новая информация.",
    "Тебя ждёт приятный разговор или интересное знакомство.",
    "Сегодня удача может оказаться на стороне любопытных.",
    "Самое время закончить одно маленькое дело и освободить голову.",
    "Кто-то оценит твою помощь, даже если не скажет об этом сразу.",
    "Сегодня лучше выбрать спокойный темп и не спешить.",
    "Впереди может появиться повод для хорошей новости.",
    "Случайная находка сегодня может оказаться полезной.",
    "Попробуй посмотреть на привычную вещь под другим углом.",
    "Сегодня подходящий день, чтобы предложить свою идею.",
    "Небольшой перерыв поможет взглянуть на задачу свежим взглядом.",
    "Твой юмор сегодня может разрядить любую неловкую ситуацию.",
    "Неожиданный поворот сделает день интереснее.",
    "Сегодня стоит довериться плану, который ты хорошо обдумал.",
    "Один добрый поступок может запустить цепочку приятных событий.",
    "Возможно, сегодня ты узнаешь что-то действительно любопытное.",
    "Не сравнивай свой темп с чужим — двигайся в своём.",
    "Сегодня хороший момент, чтобы написать человеку, с которым давно не общался.",
    "Маленькая победа тоже заслуживает внимания.",
    "Тебя может удивить решение, которое сначала казалось очевидным.",
    "Сегодня полезно оставить немного места для спонтанности.",
    "Скоро появится возможность проявить смекалку.",
    "Неожиданная поддержка может прийти оттуда, откуда не ждёшь.",
    "Сегодня лучше задать вопрос, чем строить догадки.",
    "Твоя настойчивость поможет разобраться с непростой задачей.",
    "День может закончиться лучше, чем начинался.",
    "Попробуй сегодня что-нибудь новое — хотя бы в мелочи.",
    "Кто-то заметит твоё старание.",
    "Сегодня хороший день для свежего старта.",
    "Не каждую мелочь нужно принимать близко к сердцу.",
    "Тебя ждёт маленький повод собой гордиться.",
    "Сохрани интерес к тому, что тебе действительно нравится.",
    "Сегодня случайный разговор может подарить хорошую мысль.",
    "Лучшее решение может оказаться проще, чем кажется.",
    "Не бойся попросить объяснить то, что пока непонятно.",
    "Сегодня твоя внимательность сыграет важную роль.",
    "Пусть хотя бы одно дело сегодня будет сделано с удовольствием.",
)

def _get_daily_prediction(user_id: int) -> str:
    # Общая дата UTC: один и тот же прогноз сохраняется для пользователя
    # на весь календарный день и не меняется при повторных нажатиях.
    day = datetime.now(timezone.utc).date().isoformat()

    with sqlite3.connect(DB_PATH, timeout=30) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS daily_predictions (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                prediction TEXT NOT NULL,
                PRIMARY KEY (user_id, day)
            )
        """)
        db.execute("DELETE FROM daily_predictions WHERE day < ?", (day,))
        db.execute(
            """
            INSERT OR IGNORE INTO daily_predictions
            (user_id, day, prediction)
            VALUES (?, ?, ?)
            """,
            (user_id, day, random.choice(PREDICTIONS)),
        )
        row = db.execute(
            "SELECT prediction FROM daily_predictions WHERE user_id = ? AND day = ?",
            (user_id, day),
        ).fetchone()
        db.commit()

    return row[0]


def register_daily_prediction(dp):
    @dp.inline_query(
        F.query.lower().in_({
            "предсказание",
            "предсказание дня",
            "прогноз дня",
            "prediction",
            "prediction day",
        })
    )
    async def daily_prediction_inline(query: InlineQuery):
        result = InlineQueryResultArticle(
            id="daily_prediction",
            title="🔮 Предсказание дня",
            description="Каждый участник получит своё личное предсказание",
            input_message_content=InputTextMessageContent(
                message_text=(
                    "🔮 ПРЕДСКАЗАНИЕ ДНЯ\n\n"
                    "У каждого участника будет своё личное предсказание.\n"
                    "Нажми кнопку — результат увидишь только ты.\n\n"
                    "✨ Одно предсказание на человека в день."
                )
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="🔮 Получить предсказание",
                    callback_data="dp:reveal",
                )
            ]]),
        )
        await query.answer([result], cache_time=0, is_personal=True)

    @dp.callback_query(F.data == "dp:reveal")
    async def daily_prediction_reveal(call: CallbackQuery):
        try:
            prediction = _get_daily_prediction(call.from_user.id)
        except Exception as error:
            print(f"Daily prediction error: {error}")
            await call.answer(
                "Не удалось получить предсказание. Попробуй ещё раз.",
                show_alert=True,
            )
            return

        await call.answer(
            f"🔮 Твоё предсказание на сегодня:\n\n{prediction}",
            show_alert=True,
        )
