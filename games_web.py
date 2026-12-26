"""UGRAX Games web portal routes and lightweight multiplayer rooms."""

import asyncio
import json
import re
import secrets
import time
from pathlib import Path

from aiohttp import WSMsgType, web

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "games.html"
ROOM_TTL = 3 * 60 * 60
MAX_PLAYERS = 2
PARTY_MAX_PLAYERS = 8
PARTY_GAMES = {"mafia", "crocodile", "spy"}
TWO_PLAYER_GAMES = {"ttt", "rps", "dice", "coin", "animal"}

CROCODILE_WORDS = [
    "самолёт", "подводная лодка", "пингвин", "микрофон", "велосипед",
    "космонавт", "пылесос", "динозавр", "пожарный", "пианино",
    "мороженое", "паутина", "чемодан", "робот", "попкорн",
    "светофор", "бабочка", "телескоп", "скейтборд", "черепаха",
    "водопад", "пират", "снежный человек", "воздушный шар", "ракета",
    "зубная щётка", "кактус", "дракон", "гамбургер", "вертолёт",
    "акула", "пиратский корабль", "корона", "будильник", "фламинго",
    "шахматы", "гитара", "молния", "пауза", "жираф",
]

SPY_LOCATIONS = [
    "Аэропорт", "Больница", "Школа", "Космическая станция", "Пляж",
    "Ресторан", "Кинотеатр", "Зоопарк", "Полицейский участок", "Музей",
    "Отель", "Поезд", "Стадион", "Супермаркет", "Пиратский корабль",
    "Цирк", "Библиотека", "Аквапарк", "Горнолыжный курорт", "Телестудия",
]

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
    if game == "mafia":
        return {
            "phase": "lobby", "roles": {}, "alive": {},
            "night_actions": {}, "votes": {}, "checks": {},
            "round": 1, "last_report": "", "result": None,
        }
    if game == "spy":
        return {
            "phase": "lobby", "roles": {}, "location": "",
            "votes": {}, "result": None,
        }
    if game == "crocodile":
        return {
            "phase": "lobby", "drawer": None, "word": "",
            "round": 0, "strokes": [], "scores": {},
            "deadline": None, "round_result": "",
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
        "host": None,
        "max_players": PARTY_MAX_PLAYERS if game in PARTY_GAMES else MAX_PLAYERS,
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
    game = room["game"]

    if game == "animal":
        state["secret"] = (
            state.get("secret")
            if room["players"] and room["players"][0]["id"] == player_id
            else None
        )

    if game == "mafia":
        roles = state.get("roles", {})
        actions = state.get("night_actions", {})
        checks = state.get("checks", {})
        state.pop("roles", None)
        state.pop("night_actions", None)
        state.pop("checks", None)
        votes = state.pop("votes", {})
        state["my_role"] = roles.get(player_id)
        state["my_action_done"] = bool(
            actions.get(state.get("my_role"))
        ) if state.get("my_role") in {"mafia", "detective", "doctor"} else False
        state["my_check_result"] = checks.get(player_id)
        state["votes_count"] = len(votes)
        if room["finished"]:
            state["role_reveal"] = roles

    if game == "spy":
        roles = state.get("roles", {})
        votes = state.pop("votes", {})
        my_role = roles.get(player_id)
        location = state.pop("location", None)
        state.pop("roles", None)
        state["my_role"] = my_role
        state["my_location"] = location if my_role == "crew" else None
        state["votes_count"] = len(votes)
        state["my_voted"] = player_id in votes
        if room["finished"]:
            state["role_reveal"] = roles

    if game == "crocodile":
        word = state.get("word", "")
        drawer = state.get("drawer")
        if state.get("phase") == "drawing":
            state["my_word"] = word if drawer == player_id else None
            state.pop("word", None)
        else:
            state["my_word"] = None
            if state.get("phase") != "round_end":
                state.pop("word", None)

    players = []
    for p in room["players"]:
        item = {
            "id": p["id"],
            "name": p["name"],
            "online": p.get("ws") is not None,
        }
        if game == "mafia":
            item["alive"] = bool(room["state"].get("alive", {}).get(p["id"], True))
        if game == "crocodile":
            item["score"] = room["state"].get("scores", {}).get(p["id"], 0)
        players.append(item)

    return {
        "type": "state",
        "room": room["id"],
        "game": game,
        "players": players,
        "you": player_id,
        "host": room.get("host"),
        "started": room["started"],
        "finished": room["finished"],
        "min_players": 4 if game == "mafia" else (3 if game in PARTY_GAMES else 2),
        "max_players": room.get("max_players", MAX_PLAYERS),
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


def _start_mafia(room):
    player_ids = [p["id"] for p in room["players"]]
    roles = ["mafia", "detective"]
    if len(player_ids) >= 5:
        roles.append("doctor")
    roles.extend(["citizen"] * (len(player_ids) - len(roles)))
    secrets.SystemRandom().shuffle(roles)
    role_map = dict(zip(player_ids, roles))
    room["state"] = {
        "phase": "night",
        "roles": role_map,
        "alive": {pid: True for pid in player_ids},
        "night_actions": {"mafia": None, "detective": None, "doctor": None},
        "votes": {},
        "checks": {},
        "round": 1,
        "last_report": "Наступила ночь. Город засыпает.",
        "result": None,
    }
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []


def _start_spy(room):
    player_ids = [p["id"] for p in room["players"]]
    spy_id = secrets.choice(player_ids)
    room["state"] = {
        "phase": "discussion",
        "roles": {pid: ("spy" if pid == spy_id else "crew") for pid in player_ids},
        "location": secrets.choice(SPY_LOCATIONS),
        "votes": {},
        "result": None,
    }
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []


def _start_crocodile_round(room, round_number):
    players = room["players"]
    drawer = players[(round_number - 1) % len(players)]["id"]
    state = room["state"]
    state.update({
        "phase": "drawing",
        "drawer": drawer,
        "word": secrets.choice(CROCODILE_WORDS),
        "round": round_number,
        "strokes": [],
        "deadline": _now() + 60,
        "round_result": "",
        "last_guess": "",
    })
    room["started"] = True
    room["finished"] = False
    room["last_active"] = _now()
    asyncio.create_task(_crocodile_timeout(room["id"], round_number))


async def _crocodile_timeout(room_id, round_number):
    await asyncio.sleep(60)
    room = ROOMS.get(room_id)
    if not room:
        return
    lock = ROOM_LOCKS.get(room_id)
    if not lock:
        return
    async with lock:
        state = room["state"]
        if state.get("phase") == "drawing" and state.get("round") == round_number:
            state["phase"] = "round_end"
            state["round_result"] = "Время вышло! Загаданное слово: " + state.get("word", "")
            state["deadline"] = None
            room["last_active"] = _now()
            await _broadcast(room)


def _mafia_check_winner(room):
    state = room["state"]
    roles = state["roles"]
    alive = state["alive"]
    mafia_alive = sum(1 for pid, role in roles.items() if role == "mafia" and alive.get(pid))
    town_alive = sum(1 for pid, role in roles.items() if role != "mafia" and alive.get(pid))
    if mafia_alive == 0:
        room["finished"] = True
        state["phase"] = "end"
        state["result"] = {"text": "Мирные жители победили! Мафия разоблачена."}
        return True
    if mafia_alive >= town_alive:
        room["finished"] = True
        state["phase"] = "end"
        state["result"] = {"text": "Мафия победила! Город оказался во власти мафии."}
        return True
    return False


def _resolve_mafia_night(room):
    state = room["state"]
    roles = state["roles"]
    alive = state["alive"]
    actions = state["night_actions"]
    target = actions.get("mafia")
    protected = actions.get("doctor")
    if target and target != protected and alive.get(target):
        alive[target] = False
        target_name = next((p["name"] for p in room["players"] if p["id"] == target), "Игрок")
        state["last_report"] = f"Ночью выбыл игрок {target_name}."
    else:
        state["last_report"] = "Этой ночью никто не выбыл."
    detective_target = actions.get("detective")
    detective_id = next((pid for pid, role in roles.items() if role == "detective"), None)
    if detective_id and detective_target:
        target_name = next((p["name"] for p in room["players"] if p["id"] == detective_target), "Игрок")
        state["checks"][detective_id] = {
            "text": f"Проверка: {target_name} {'— мафия' if roles.get(detective_target) == 'mafia' else '— не мафия'}."
        }
    if _mafia_check_winner(room):
        return
    state["phase"] = "day"
    state["votes"] = {}
    state["night_actions"] = {"mafia": None, "detective": None, "doctor": None}


def _mafia_maybe_resolve_night(room):
    state = room["state"]
    roles = state["roles"]
    alive = state["alive"]
    actions = state["night_actions"]
    required = [role for role in ("mafia", "detective", "doctor")
                if any(r == role and alive.get(pid) for pid, r in roles.items())]
    if all(actions.get(role) is not None for role in required):
        _resolve_mafia_night(room)


def _resolve_mafia_vote(room):
    state = room["state"]
    votes = state["votes"]
    counts = {}
    for target in votes.values():
        counts[target] = counts.get(target, 0) + 1
    if not counts:
        state["last_report"] = "Голосование не состоялось."
    else:
        highest = max(counts.values())
        winners = [pid for pid, count in counts.items() if count == highest]
        if len(winners) != 1:
            state["last_report"] = "Голоса разделились поровну. Никого не исключили."
        else:
            eliminated = winners[0]
            state["alive"][eliminated] = False
            name = next((p["name"] for p in room["players"] if p["id"] == eliminated), "Игрок")
            role = state["roles"].get(eliminated, "citizen")
            role_names = {"mafia": "мафией", "detective": "детективом", "doctor": "доктором", "citizen": "мирным жителем"}
            state["last_report"] = f"Город исключил {name}. Его роль: {role_names.get(role, 'мирный житель')}."
    if _mafia_check_winner(room):
        return
    state["round"] += 1
    state["phase"] = "night"
    state["votes"] = {}
    state["night_actions"] = {"mafia": None, "detective": None, "doctor": None}


def _normalize_word(value):
    value = str(value or "").casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", "", value)


async def _handle_create(ws, data, name):
    game = str(data.get("game", ""))
    allowed = TWO_PLAYER_GAMES | PARTY_GAMES
    if game not in allowed:
        await _send(ws, {"type": "error", "message": "Неизвестная игра."})
        return None
    room = _new_room(game)
    pid = _new_id(12)
    room["host"] = pid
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

    if room["game"] in PARTY_GAMES and room["started"]:
        await _send(ws, {"type": "error", "message": "Эта игра уже началась. Попроси ведущего создать новую комнату."})
        return None

    max_players = room.get("max_players", MAX_PLAYERS)
    if len(room["players"]) >= max_players:
        await _send(ws, {"type": "error", "message": f"Комната заполнена (максимум {max_players} игроков)."})
        return None

    pid = _new_id(12)
    room["players"].append({"id": pid, "name": name[:32] or f"Игрок {len(room['players']) + 1}", "ws": ws})
    room["last_active"] = _now()
    if room["game"] in TWO_PLAYER_GAMES and len(room["players"]) == MAX_PLAYERS:
        room["started"] = True
    await _send(ws, {"type": "joined", "room": room_id, "you": pid, "game": room["game"]})
    await _broadcast(room)
    return room_id, pid


async def _handle_room_action(room, player_id, action, data):
    player = _player(room, player_id)
    if not player:
        return "Ты не участвуешь в этой игре."

    if action == "rematch":
        if not room["finished"]:
            return "Сначала нужно закончить текущую партию."
        ready = room.setdefault("rematch_ready", [])
        if player_id not in ready:
            ready.append(player_id)
        required = len(room["players"])
        if len(ready) >= required:
            room["rematch_ready"] = []
            if room["game"] == "mafia":
                _start_mafia(room)
            elif room["game"] == "spy":
                _start_spy(room)
            else:
                room["state"] = _initial_game_state(room["game"])
                room["finished"] = False
                room["started"] = True
        room["last_active"] = _now()
        return None

    if room["game"] in PARTY_GAMES and action == "start_party":
        if room.get("host") != player_id:
            return "Начать игру может только создатель комнаты."
        if room["started"]:
            return "Эта игра уже началась."
        minimum = 4 if room["game"] == "mafia" else 3
        if len(room["players"]) < minimum:
            return f"Для этой игры нужно минимум {minimum} игрока. Сейчас в комнате: {len(room['players'])}."
        if room["game"] == "mafia":
            _start_mafia(room)
        elif room["game"] == "spy":
            _start_spy(room)
        elif room["game"] == "crocodile":
            room["state"] = _initial_game_state("crocodile")
            room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
            _start_crocodile_round(room, 1)
        room["last_active"] = _now()
        return None

    if room["finished"]:
        return "Эта игра уже завершена. Нажмите «Играть снова», чтобы начать новый раунд."
    if not room["started"]:
        return "Ожидаем, пока ведущий начнёт игру."

    players = room["players"]
    state = room["state"]
    role = next(i for i, p in enumerate(players) if p["id"] == player_id)

    if room["game"] == "mafia":
        if action in {"mafia_kill", "detective_check", "doctor_heal"}:
            if state.get("phase") != "night":
                return "Сейчас день. Дождись следующей ночи."
            actor_role = state["roles"].get(player_id)
            expected = {"mafia_kill": "mafia", "detective_check": "detective", "doctor_heal": "doctor"}[action]
            if actor_role != expected:
                return "Эта ночная команда не для твоей роли."
            if not state["alive"].get(player_id):
                return "Выбывшие игроки больше не действуют."
            target = str(data.get("target", ""))
            if target == player_id or target not in state["alive"] or not state["alive"].get(target):
                return "Выбери другого живого игрока."
            slot = {"mafia": "mafia", "detective": "detective", "doctor": "doctor"}[actor_role]
            if state["night_actions"].get(slot) is not None:
                return "Ты уже сделал ночной ход."
            state["night_actions"][slot] = target
            _mafia_maybe_resolve_night(room)
            room["last_active"] = _now()
            return None

        if action == "mafia_vote":
            if state.get("phase") != "day":
                return "Голосовать можно только днём."
            if not state["alive"].get(player_id):
                return "Выбывшие игроки не голосуют."
            target = str(data.get("target", ""))
            if target == player_id or target not in state["alive"] or not state["alive"].get(target):
                return "Выбери другого живого игрока."
            if player_id in state["votes"]:
                return "Ты уже проголосовал."
            state["votes"][player_id] = target
            living = [pid for pid, alive in state["alive"].items() if alive]
            if all(pid in state["votes"] for pid in living):
                _resolve_mafia_vote(room)
            room["last_active"] = _now()
            return None

    if room["game"] == "spy" and action == "spy_vote":
        if state.get("phase") != "discussion":
            return "Голосование уже завершено."
        target = str(data.get("target", ""))
        valid = {p["id"] for p in players if p["id"] != player_id}
        if target not in valid:
            return "Выбери другого игрока."
        if player_id in state["votes"]:
            return "Ты уже проголосовал."
        state["votes"][player_id] = target
        if len(state["votes"]) == len(players):
            counts = {}
            for voted in state["votes"].values():
                counts[voted] = counts.get(voted, 0) + 1
            high = max(counts.values())
            top = [pid for pid, count in counts.items() if count == high]
            suspected = top[0] if len(top) == 1 else None
            spy_id = next((pid for pid, r in state["roles"].items() if r == "spy"), None)
            state["phase"] = "end"
            room["finished"] = True
            if suspected == spy_id:
                state["result"] = {"text": "Команда победила! Шпиона вычислили."}
            else:
                state["result"] = {"text": "Шпион победил! Голосование не раскрыло его."}
            state["spy_id"] = spy_id
        room["last_active"] = _now()
        return None

    if room["game"] == "crocodile":
        if action == "draw_line":
            if state.get("phase") != "drawing" or state.get("drawer") != player_id:
                return "Рисовать может только тот, кому показано слово."
            raw = data.get("line") or {}
            try:
                line = {
                    "x1": max(0.0, min(1.0, float(raw.get("x1")))),
                    "y1": max(0.0, min(1.0, float(raw.get("y1")))),
                    "x2": max(0.0, min(1.0, float(raw.get("x2")))),
                    "y2": max(0.0, min(1.0, float(raw.get("y2")))),
                    "color": str(raw.get("color", "#ffffff")),
                    "width": max(0.002, min(0.03, float(raw.get("width", 0.006)))),
                }
            except (TypeError, ValueError):
                return "Неверная линия рисунка."
            allowed_colors = {"#ffffff", "#111111", "#ff5d73", "#ffbd4a", "#70d6a0", "#5ed8e6", "#8d79ff", "#3b82f6"}
            if line["color"] not in allowed_colors:
                line["color"] = "#ffffff"
            strokes = state.setdefault("strokes", [])
            if len(strokes) >= 1800:
                return "Слишком много линий. Очисти холст и продолжай."
            strokes.append(line)
            room["last_active"] = _now()
            return {"draw_line": line}

        if action == "clear_canvas":
            if state.get("phase") != "drawing" or state.get("drawer") != player_id:
                return "Очистить холст может только рисующий игрок."
            state["strokes"] = []
            room["last_active"] = _now()
            return {"clear_canvas": True}

        if action == "croc_guess":
            if state.get("phase") != "drawing":
                return "Раунд уже завершён."
            if player_id == state.get("drawer"):
                return "Рисующий не может угадывать слово."
            guess = str(data.get("guess", "")).strip()[:80]
            if not guess:
                return "Напиши свою догадку."
            if _normalize_word(guess) == _normalize_word(state.get("word")):
                state["phase"] = "round_end"
                state["deadline"] = None
                drawer = state.get("drawer")
                state["scores"][player_id] = state["scores"].get(player_id, 0) + 1
                state["scores"][drawer] = state["scores"].get(drawer, 0) + 1
                drawer_name = next((p["name"] for p in players if p["id"] == drawer), "Рисующий")
                guesser_name = next((p["name"] for p in players if p["id"] == player_id), "Игрок")
                state["round_result"] = f"{guesser_name} угадал слово «{state['word']}»! Очко рисующему: {drawer_name}."
            else:
                state["last_guess"] = f"{next((p['name'] for p in players if p['id'] == player_id), 'Игрок')}: {guess}"
            room["last_active"] = _now()
            return None

        if action == "next_round":
            if state.get("phase") != "round_end":
                return "Сначала закончи текущий раунд."
            if room.get("host") != player_id:
                return "Следующий раунд может запустить ведущий комнаты."
            _start_crocodile_round(room, int(state.get("round", 0)) + 1)
            room["last_active"] = _now()
            return None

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
                    outcome = await _handle_room_action(room, current_player, action, data)
                    if isinstance(outcome, str):
                        await _send(ws, {"type": "error", "message": outcome})
                    elif isinstance(outcome, dict) and "draw_line" in outcome:
                        payload = {"type": "draw_line", "line": outcome["draw_line"]}
                        for participant in list(room["players"]):
                            await _send(participant.get("ws"), payload)
                    elif isinstance(outcome, dict) and outcome.get("clear_canvas"):
                        for participant in list(room["players"]):
                            await _send(participant.get("ws"), {"type": "clear_canvas"})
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
