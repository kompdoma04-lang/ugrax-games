
import asyncio
import os
import uuid
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery, InlineQueryResultArticle,
    InputTextMessageContent, InlineKeyboardMarkup,
    InlineKeyboardButton, CallbackQuery
)

TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=TOKEN)
dp = Dispatcher()

games = {}


def rps_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✊ Камень", callback_data=f"r:{gid}:rock"),
            InlineKeyboardButton(text="✋ Бумага", callback_data=f"r:{gid}:paper"),
            InlineKeyboardButton(text="✌️ Ножницы", callback_data=f"r:{gid}:scissors")
        ]
    ])


def ttt_keyboard(gid, board):
    buttons = []
    for i in range(9):
        buttons.append(
            InlineKeyboardButton(
                text=board[i] or "▫️",
                callback_data=f"t:{gid}:{i}"
            )
        )
    return InlineKeyboardMarkup(inline_keyboard=[
        buttons[0:3], buttons[3:6], buttons[6:9]
    ])


@dp.inline_query()
async def inline_games(query: InlineQuery):
    results = []

    for game_type, title, description in [
        ("rps", "✊ Камень, ножницы, бумага", "Играй с другом"),
        ("ttt", "❌ Крестики-нолики", "Играй с другом")
    ]:
        gid = uuid.uuid4().hex[:8]

        if game_type == "rps":
            games[gid] = {
                "type": "rps",
                "moves": {},
                "message": "✊ КАМЕНЬ, НОЖНИЦЫ, БУМАГА\n\n"
                           "Два игрока выбирают ход!\n"
                           "Выборы будут раскрыты одновременно."
            }
            text = games[gid]["message"]
            keyboard = rps_keyboard(gid)
        else:
            games[gid] = {
                "type": "ttt",
                "board": [""] * 9,
                "players": {},
                "turn": "X",
                "message": "❌ КРЕСТИКИ-НОЛИКИ\n\n"
                           "Первый игрок будет ❌, второй — ⭕."
            }
            text = games[gid]["message"]
            keyboard = ttt_keyboard(gid, games[gid]["board"])

        results.append(
            InlineQueryResultArticle(
                id=gid,
                title=title,
                description=description,
                input_message_content=InputTextMessageContent(
                    message_text=text
                ),
                reply_markup=keyboard
            )
        )

    await query.answer(results, cache_time=0, is_personal=True)


def rps_winner(a, b):
    if a == b:
        return "Ничья!"
    wins = {
        "rock": "scissors",
        "scissors": "paper",
        "paper": "rock"
    }
    return "Победил первый игрок!" if wins[a] == b else "Победил второй игрок!"


@dp.callback_query(F.data.startswith("r:"))
async def rps_game(call: CallbackQuery):
    _, gid, move = call.data.split(":")

    game = games.get(gid)
    if not game:
        await call.answer("Игра уже закончилась.", show_alert=True)
        return

    user = call.from_user.id
    moves = game["moves"]

    if user in moves:
        await call.answer("Ты уже сделал свой ход!")
        return

    if len(moves) >= 2:
        await call.answer("Игра уже завершена.")
        return

    moves[user] = move
    await call.answer("Ход принят! Он скрыт от соперника.")

    if len(moves) == 1:
        game["message"] = (
            "✊ КАМЕНЬ, НОЖНИЦЫ, БУМАГА\n\n"
            "⏳ Ожидаем второго игрока..."
        )
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=game["message"],
            reply_markup=rps_keyboard(gid)
        )
        return

    values = list(moves.values())
    names = {
        "rock": "✊ Камень",
        "paper": "✋ Бумага",
        "scissors": "✌️ Ножницы"
    }

    result = rps_winner(values[0], values[1])

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=(
            "🏁 ИГРА ЗАВЕРШЕНА!\n\n"
            f"Первый игрок: {names[values[0]]}\n"
            f"Второй игрок: {names[values[1]]}\n\n"
            f"🏆 {result}"
        ),
        reply_markup=None
    )
    games.pop(gid, None)


@dp.callback_query(F.data.startswith("t:"))
async def ttt_game(call: CallbackQuery):
    _, gid, cell = call.data.split(":")
    cell = int(cell)

    game = games.get(gid)
    if not game:
        await call.answer("Игра уже закончилась.")
        return

    board = game["board"]
    players = game["players"]
    user = call.from_user.id

    if user not in players:
        if len(players) >= 2:
            await call.answer("В этой игре уже два игрока.")
            return

        symbol = "X" if len(players) == 0 else "O"
        players[user] = symbol

    symbol = players[user]

    if symbol != game["turn"]:
        await call.answer("Сейчас ход другого игрока.")
        return

    if board[cell]:
        await call.answer("Эта клетка занята.")
        return

    board[cell] = symbol

    lines = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]

    winner = None
    for a, b, c in lines:
        if board[a] == board[b] == board[c] != "":
            winner = symbol

    if winner:
        text = f"🏆 Победили {'❌' if winner == 'X' else '⭕'}!"
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text=text,
            reply_markup=None
        )
        games.pop(gid, None)
        await call.answer("Победа!")
        return

    if all(board):
        await bot.edit_message_text(
            inline_message_id=call.inline_message_id,
            text="🤝 Ничья!",
            reply_markup=None
        )
        games.pop(gid, None)
        await call.answer()
        return

    game["turn"] = "O" if symbol == "X" else "X"
    next_symbol = "❌" if game["turn"] == "X" else "⭕"

    await bot.edit_message_text(
        inline_message_id=call.inline_message_id,
        text=f"❌ КРЕСТИКИ-НОЛИКИ\n\nХод: {next_symbol}",
        reply_markup=ttt_keyboard(gid, board)
    )
    await call.answer("Ход сделан!")


async def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
