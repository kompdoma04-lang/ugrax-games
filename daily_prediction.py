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

# 10 x 10 x 10 = 1000 уникальных сочетаний ежедневных фраз.
# Каждая комбинация состоит из трёх самостоятельных добрых и нейтральных мыслей.
PREDICTION_OPENINGS = (
    "Сегодня хороший день, чтобы попробовать что-то новое.",
    "Сегодня стоит дать себе немного времени на отдых.",
    "Возможно, сегодня тебя ждёт приятная неожиданность.",
    "Сегодня маленький шаг может приблизить тебя к большой цели.",
    "Похоже, день подходит для свежих идей и планов.",
    "Сегодня полезно замечать хорошие мелочи вокруг.",
    "Возможно, случайный разговор окажется интересным.",
    "Сегодня можно спокойно разобраться с тем, что давно откладывал.",
    "Пусть сегодня найдётся повод улыбнуться.",
    "Сегодня лучше довериться своему любопытству.",
)

PREDICTION_MIDDLES = (
    "Кто-то может поделиться с тобой хорошей новостью.",
    "Небольшая задача окажется проще, чем казалось.",
    "Твоя внимательность поможет заметить важную деталь.",
    "Старая идея может получить неожиданное продолжение.",
    "Разговор с близким человеком поднимет настроение.",
    "У тебя появится шанс узнать что-то полезное.",
    "Небольшая помощь с твоей стороны будет кстати.",
    "Привычный маршрут или план может привести к интересной находке.",
    "Чужая точка зрения поможет посмотреть на вопрос иначе.",
    "Один из сегодняшних моментов запомнится надолго.",
)

PREDICTION_ENDINGS = (
    "Не торопись — всему своё время.",
    "Оставь немного места для спонтанности.",
    "Не забывай замечать собственные маленькие победы.",
    "Хорошая идея может прийти в самый обычный момент.",
    "Будь открыт новым впечатлениям и сохраняй спокойствие.",
    "Если что-то не получится сразу, попробуй ещё раз позже.",
    "Иногда самый простой план оказывается самым удачным.",
    "Не сравнивай свой путь с чужим — двигайся в своём темпе.",
    "Пусть хотя бы одно дело сегодня принесёт удовольствие.",
    "И помни: даже обычный день может стать хорошим.",
)

PREDICTIONS = tuple(
    f"{opening} {middle} {ending}"
    for opening in PREDICTION_OPENINGS
    for middle in PREDICTION_MIDDLES
    for ending in PREDICTION_ENDINGS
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

        # Inline-сообщение редактируется прямо в чате вместо всплывающего окна.
        result_text = f"🔮 ПРЕДСКАЗАНИЕ ДНЯ\n\n{prediction}"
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
            print(f"Daily prediction edit error: {error}")
            await call.answer("Не удалось обновить сообщение. Попробуй ещё раз.")
