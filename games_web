"""UGRAX Games web portal routes and lightweight multiplayer rooms."""

import asyncio
import json
import secrets
import time
from pathlib import Path

from aiohttp import WSMsgType, web

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "games.html"
ROOM_TTL = 3 * 60 * 60
MAX_PLAYERS = 2

ANIMALS = [
    "🐶 Собака", "🐱 Кошка", "🐻 Медведь", "🦊 Лиса", "🐺 Волк",
    "🐰 Кролик", "🦁 Лев", "🐯 Тигр", "🐸 Лягушка", "🐵 Обезьяна",
    "🐼 Панда", "🐨 Коала", "🐮 Корова", "🐷 Свинья", "🐴 Лошадь",
    "🐘 Слон", "🦒 Жираф", "🦓 Зебра", "🐧 Пингвин", "🐬 Дельфин",
]

MAGIC_ANSWERS = [
    "Да", "Нет", "Может быть", "Скорее да", "Скорее нет",
    "Определённо да", "Определённо нет", "Не сегодня", "Спроси позже",
    "Пока неизвестно", "Шансы высоки", "Шансы малы",
    "Всё указывает на «да»", "Знаки говорят «нет»",
    "Не рассчитывай на это", "Время покажет", "Ответ скрыт",
    "Никогда", "Очень вероятно", "Маловероятно",
    "Вполне возможно", "Похоже на правду", "Лучше подожди",
    "Сейчас не время", "Вселенная пока молчит", "Вероятность есть",
    "Ответ положительный", "Ответ отрицательный", "Почти наверняка",
    "Сомнительно", "Даже не сомневайся", "Есть препятствия",
    "Хороший знак", "Плохой знак", "Попробуй ещё раз позже",
    "Сложно сказать", "Всё возможно", "Не исключено", "Пока нет",
    "Однозначно!",
]

ROOMS = {}
BOXES = {}
ROOM_LOCKS = {}


def _now():
    return time.time()


def _cleanup_expired():
    now = _now()
    expired_rooms = [
        rid for rid, room in ROOMS.items()
        if now - room.get("last_active", room["created"]) > ROOM_TTL
    ]
    for room_id in expired_rooms:
        ROOMS.pop(room_id, None)
        ROOM_LOCKS.pop(room_id, None)
    for box_id in [bid for bid, box in BOXES.items() if now - box["created"] > ROOM_TTL]:
        BOXES.pop(box_id, None)


def _new_id(length=7):
    return secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:length].upper()


def _initial_game_state(game):
    """Return a clean state for a new round without replacing the party."""
    if game == "ttt":
        return {"board": [None] * 9, "turn": "X", "winner": None}
    if game == "rps":
        return {"picks": {}}
    if game == "dice":
        return {"rolls": {}}
    if game == "coin":
        return {"picks": {}, "result": None}
    if game == "animal":
        return {
            "animals": list(ANIMALS),
            "remaining": list(range(len(ANIMALS))),
            "secret": None,
            "last_answer": None,
            "phase": "choose",
        }
    return {}


def _new_room(game):
    _cleanup_expired()
    room_id = _new_id()
    while room_id in ROOMS:
        room_id = _new_id()
    room = {
        "id": room_id,
        "game": game,
        "created": _now(),
        "last_active": _now(),
        "players": [],
        "started": False,
        "finished": False,
        "rematch_ready": [],
        "state": _initial_game_state(game),
    }
    ROOMS[room_id] = room
    ROOM_LOCKS[room_id] = asyncio.Lock()
    return room


def _player(room, player_id):
    for player in room["players"]:
        if player["id"] == player_id:
            return player
    return None


def _safe_state(room, player_id):
    state = dict(room["state"])
    if room["game"] == "animal":
        state["secret"] = (
            state.get("secret")
            if room["players"] and room["players"][0]["id"] == player_id
            else None
        )
    players = [
        {"id": p["id"], "name": p["name"], "online": p.get("ws") is not None}
        for p in room["players"]
    ]
    return {
        "type": "state",
        "room": room["id"],
        "game": room["game"],
        "players": players,
        "you": player_id,
        "started": room["started"],
        "finished": room["finished"],
        "rematch_ready": list(room.get("rematch_ready", [])),
        "state": state,
    }


async def _send(ws, payload):
    if ws is None or ws.closed:
        return
    try:
        await ws.send_str(json.dumps(payload, ensure_ascii=False))
    except (ConnectionError, RuntimeError):
        pass


async def _broadcast(room):
    for player in list(room["players"]):
        await _send(player.get("ws"), _safe_state(room, player["id"]))


def _winner_ttt(board):
    lines = (
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6),
    )
    for line in lines:
        a, b, c = line
        if board[a] and board[a] == board[b] == board[c]:
            return board[a], line
    return None, None


def _set_result(room, winner_id=None, draw=False, text=None):
    room["finished"] = True
    room["rematch_ready"] = []
    room["state"]["result"] = {
        "winner": winner_id,
        "draw": bool(draw),
        "text": text or ("Ничья!" if draw else "Игра завершена"),
    }


async def _handle_create(ws, data, name):
    game = str(data.get("game", ""))
    if game not in {"ttt", "rps", "dice", "coin", "animal"}:
        await _send(ws, {"type": "error", "message": "Неизвестная игра."})
        return None
    room = _new_room(game)
    pid = _new_id(12)
    room["players"].append({"id": pid, "name": name[:32] or "Игрок 1", "ws": ws})
    await _send(ws, {"type": "created", "room": room["id"], "you": pid, "game": game})
    await _broadcast(room)
    return room["id"], pid


async def _handle_join(ws, data, name):
    room_id = str(data.get("room", "")).upper()
    room = ROOMS.get(room_id)
    if not room or _now() - room.get("last_active", room["created"]) > ROOM_TTL:
        await _send(ws, {"type": "error", "message": "Комната не найдена или срок её действия истёк."})
        return None

    pid = str(data.get("pid", ""))
    existing = _player(room, pid) if pid else None
    if existing:
        existing["ws"] = ws
        room["last_active"] = _now()
        await _send(ws, {"type": "joined", "room": room_id, "you": pid, "game": room["game"]})
        await _broadcast(room)
        return room_id, pid

    if len(room["players"]) >= MAX_PLAYERS:
        await _send(ws, {"type": "error", "message": "В этой комнате уже два игрока."})
        return None

    pid = _new_id(12)
    room["players"].append({"id": pid, "name": name[:32] or f"Игрок {len(room['players']) + 1}", "ws": ws})
    room["last_active"] = _now()
    if len(room["players"]) == MAX_PLAYERS:
        room["started"] = True
    await _send(ws, {"type": "joined", "room": room_id, "you": pid, "game": room["game"]})
    await _broadcast(room)
    return room_id, pid


async def _handle_room_action(room, player_id, action, data):
    if not _player(room, player_id):
        return "Ты не участвуешь в этой игре."

    # Both players must agree before the same room starts another round.
    if action == "rematch":
        if not room["finished"]:
            return "Сначала нужно закончить текущую партию."
        if len(room["players"]) != MAX_PLAYERS:
            return "Для новой партии нужны оба игрока."
        ready = room.setdefault("rematch_ready", [])
        if player_id not in ready:
            ready.append(player_id)
        if len(ready) == MAX_PLAYERS:
            room["state"] = _initial_game_state(room["game"])
            room["finished"] = False
            room["started"] = True
            room["rematch_ready"] = []
        room["last_active"] = _now()
        return None

    if room["finished"]:
        return "Эта игра уже завершена. Нажми «Играть снова», чтобы начать новый раунд."
    if not room["started"]:
        return "Ожидаем второго игрока."

    players = room["players"]
    state = room["state"]
    role = next(i for i, p in enumerate(players) if p["id"] == player_id)

    if room["game"] == "ttt" and action == "move":
        try:
            index = int(data.get("index"))
        except (TypeError, ValueError):
            return "Некорректная клетка."
        if not 0 <= index < 9:
            return "Некорректная клетка."
        mark = state["turn"]
        if role != (0 if mark == "X" else 1):
            return "Сейчас не твой ход."
        if state["board"][index] is not None:
            return "Эта клетка уже занята."
        state["board"][index] = mark
        winner, line = _winner_ttt(state["board"])
        if winner:
            state["winning_line"] = list(line)
            _set_result(room, players[0 if winner == "X" else 1]["id"], text=f"Победили {winner}!")
        elif all(state["board"]):
            _set_result(room, draw=True, text="Ничья!")
        else:
            state["turn"] = "O" if mark == "X" else "X"
        room["last_active"] = _now()
        return None

    if room["game"] == "rps" and action == "pick":
        choice = data.get("choice")
        if choice not in {"rock", "paper", "scissors"}:
            return "Некорректный выбор."
        picks = state["picks"]
        if str(role) in picks:
            return "Ты уже сделал выбор."
        picks[str(role)] = choice
        if len(picks) == 2:
            a, b = picks["0"], picks["1"]
            if a == b:
                _set_result(room, draw=True, text="Ничья!")
            elif (a, b) in (("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")):
                _set_result(room, players[0]["id"], text=f"Победил {players[0]['name']}!")
            else:
                _set_result(room, players[1]["id"], text=f"Победил {players[1]['name']}!")
        room["last_active"] = _now()
        return None

    if room["game"] == "dice" and action == "roll":
        rolls = state["rolls"]
        if str(role) in rolls:
            return "Ты уже бросил кубик."
        rolls[str(role)] = secrets.randbelow(12) + 1
        if len(rolls) == 2:
            a, b = rolls["0"], rolls["1"]
            if a == b:
                _set_result(room, draw=True, text="Выпало одинаковое число — ничья!")
            else:
                wi = 0 if a > b else 1
                _set_result(room, players[wi]["id"], text=f"Победил {players[wi]['name']}!")
        room["last_active"] = _now()
        return None

    if room["game"] == "coin" and action == "pick":
        choice = data.get("choice")
        if choice not in {"heads", "tails"}:
            return "Некорректный выбор."
        picks = state["picks"]
        if str(role) in picks:
            return "Ты уже выбрал сторону."
        picks[str(role)] = choice
        if len(picks) == 2:
            outcome = secrets.choice(("heads", "tails"))
            state["coin_result"] = outcome
            winners = [i for i in range(2) if picks[str(i)] == outcome]
            if len(winners) == 2:
                _set_result(room, draw=True, text="Оба угадали!")
            elif len(winners) == 1:
                wi = winners[0]
                _set_result(room, players[wi]["id"], text=f"Угадал {players[wi]['name']}!")
            else:
                side = "Орёл" if outcome == "heads" else "Решка"
                _set_result(room, draw=True, text=f"Выпало {side} — никто не угадал.")
        room["last_active"] = _now()
        return None

    if room["game"] == "animal":
        if action == "choose_animal":
            if role != 0 or state["phase"] != "choose":
                return "Животное выбирает только первый игрок."
            try:
                index = int(data.get("index"))
            except (TypeError, ValueError):
                return "Неверное животное."
            if not 0 <= index < len(state["animals"]):
                return "Неверное животное."
            state["secret"] = index
            state["phase"] = "play"
            state["last_answer"] = None
            room["last_active"] = _now()
            return None
        if action == "answer":
            if role != 0 or state["phase"] != "play":
                return "Отвечать может только первый игрок."
            answer = data.get("answer")
            if answer not in {"yes", "no"}:
                return "Выбери «Да» или «Нет»."
            state["last_answer"] = answer
            room["last_active"] = _now()
            return None
        if action == "remove_animal":
            if role != 1 or state["phase"] != "play":
                return "Убирать животных может только второй игрок."
            try:
                index = int(data.get("index"))
            except (TypeError, ValueError):
                return "Неверное животное."
            if index not in state["remaining"]:
                return "Это животное уже убрано."
            if index == state["secret"]:
                _set_result(room, players[0]["id"], text=f"Ты выбрал загаданное животное: {state['animals'][index]}! Первый игрок победил.")
            else:
                state["remaining"].remove(index)
                if len(state["remaining"]) == 1:
                    _set_result(room, players[1]["id"], text=f"Осталось только загаданное животное: {state['animals'][state['secret']]}. Второй игрок победил!")
            room["last_active"] = _now()
            return None

    return "Неизвестное действие."


async def games_websocket(request):
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=32 * 1024)
    await ws.prepare(request)
    current_room = None
    current_player = None

    async for msg in ws:
        if msg.type == WSMsgType.TEXT:
            try:
                data = json.loads(msg.data)
            except json.JSONDecodeError:
                await _send(ws, {"type": "error", "message": "Некорректный запрос."})
                continue
            if not isinstance(data, dict):
                continue
            action = data.get("action")
            name = str(data.get("name", "Игрок")).strip()[:32] or "Игрок"

            if action == "create":
                created = await _handle_create(ws, data, name)
                if created:
                    current_room, current_player = created
                continue
            if action == "join":
                joined = await _handle_join(ws, data, name)
                if joined:
                    current_room, current_player = joined
                continue
            if action == "create_box":
                secret_text = str(data.get("secret", "")).strip()[:500]
                if not secret_text:
                    await _send(ws, {"type": "error", "message": "Сначала напиши секрет."})
                else:
                    _cleanup_expired()
                    box_id = _new_id(9)
                    BOXES[box_id] = {"secret": secret_text, "created": _now()}
                    await _send(ws, {"type": "box_created", "box": box_id})
                continue
            if action == "open_box":
                box_id = str(data.get("box", ""))
                box = BOXES.pop(box_id, None)
                if not box or _now() - box["created"] > ROOM_TTL:
                    await _send(ws, {"type": "error", "message": "Коробка уже недоступна."})
                else:
                    await _send(ws, {"type": "box_opened", "secret": box["secret"]})
                continue
            if action == "magic_ball":
                await _send(ws, {"type": "magic_ball_result", "answer": secrets.choice(MAGIC_ANSWERS)})
                continue
            if current_room and current_player and current_room in ROOMS:
                room = ROOMS[current_room]
                lock = ROOM_LOCKS[current_room]
                async with lock:
                    error = await _handle_room_action(room, current_player, action, data)
                    if error:
                        await _send(ws, {"type": "error", "message": error})
                    else:
                        await _broadcast(room)
        elif msg.type == WSMsgType.ERROR:
            break

    if current_room and current_room in ROOMS:
        player = _player(ROOMS[current_room], current_player)
        if player and player.get("ws") is ws:
            player["ws"] = None
            ROOMS[current_room]["last_active"] = _now()
            await _broadcast(ROOMS[current_room])
    return ws


async def games_page(request):
    if not INDEX_FILE.exists():
        raise web.HTTPInternalServerError(text="games.html is missing next to bot.py")
    return web.FileResponse(INDEX_FILE)


async def games_health(request):
    _cleanup_expired()
    return web.json_response({"status": "ok", "rooms": len(ROOMS)})


def setup_games_web(app):
    """Register the UGRAX Games website and WebSocket endpoint on bot's aiohttp app."""
    app.router.add_get("/games", games_page)
    app.router.add_get("/games/", games_page)
    app.router.add_get("/games/ws", games_websocket)
    app.router.add_get("/games/health", games_health)
