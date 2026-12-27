"""Authenticated WebSocket backend for the cooperative 3D detective mini app."""
import asyncio
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import WSMsgType, web

BASE_DIR = Path(__file__).resolve().parent
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ROOMS = {}
ROOM_LOCKS = {}
CLUE_POSITIONS = [(-4.2, -2.4), (3.8, -3.2), (-3.6, 3.4), (4.0, 3.0)]

SOLO_ROOMS = {}
SOLO_CASE_ID = "museum"


def _solo_state(guest_id):
    room = SOLO_ROOMS.get(guest_id)
    if room is None:
        import detective
        case = detective.CASES[SOLO_CASE_ID]
        room = {
            "guest": guest_id,
            "name": "Детектив",
            "x": 0.0, "z": 6.0, "rotation": 0.0,
            "found": set(),
            "wrong_guesses": 0,
            "finished": False,
            "last_active": time.time(),
            "players": {},
            "case": case,
        }
        SOLO_ROOMS[guest_id] = room
    room["last_active"] = time.time()
    return room


async def _solo_websocket(request):
    guest_id = request.query.get("guest", "")
    if len(guest_id) != 32 or any(c not in "0123456789abcdef" for c in guest_id):
        raise web.HTTPBadRequest(text="Некорректный гостевой идентификатор.")
    room = _solo_state(guest_id)
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=4096)
    await ws.prepare(request)
    room["players"][guest_id] = {"ws": ws, "name": "Детектив"}
    case = room["case"]
    await _send(ws, {
        "type": "welcome", "self": guest_id,
        "title": case["title"],
        "clues": [{"label": item[0], "description": item[1]} for item in case["clues"]],
        "found": sorted(room["found"]),
        "players": [{"id": guest_id, "name": "Детектив", "x": room["x"], "z": room["z"], "rotation": room["rotation"]}],
        "solo": True,
    })
    if len(room["found"]) >= len(case["clues"]):
        await _send(ws, {"type": "case_ready", "suspects": [{"id": item[0], "label": item[1]} for item in case["suspects"]]})
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
                continue
            try:
                data = json.loads(msg.data)
            except (ValueError, TypeError):
                continue
            action = data.get("type")
            if action == "move":
                try:
                    room["x"] = max(-8.0, min(8.0, float(data.get("x", room["x"]))))
                    room["z"] = max(-8.0, min(8.0, float(data.get("z", room["z"]))))
                    room["rotation"] = float(data.get("rotation", 0.0)) % 6.2832
                except (ValueError, TypeError):
                    continue
            elif action == "clue":
                try:
                    index = int(data.get("index", -1))
                except (ValueError, TypeError):
                    continue
                if not 0 <= index < len(case["clues"]) or index >= len(CLUE_POSITIONS):
                    continue
                cx, cz = CLUE_POSITIONS[index]
                if (room["x"] - cx) ** 2 + (room["z"] - cz) ** 2 > 8.0:
                    await _send(ws, {"type": "notice", "text": "Подойди ближе к предмету."})
                    continue
                if index in room["found"]:
                    await _send(ws, {"type": "notice", "text": "Эта улика уже изучена."})
                    continue
                room["found"].add(index)
                await _send(ws, {"type": "clue_found", "index": index, "label": case["clues"][index][0], "description": case["clues"][index][1], "found": sorted(room["found"])})
                if len(room["found"]) >= len(case["clues"]):
                    await _send(ws, {"type": "case_ready", "suspects": [{"id": item[0], "label": item[1]} for item in case["suspects"]]})
            elif action == "accuse":
                if room["finished"] or len(room["found"]) < len(case["clues"]):
                    continue
                suspect_id = str(data.get("suspect", ""))
                if suspect_id not in {item[0] for item in case["suspects"]}:
                    continue
                if suspect_id == case["answer"]:
                    room["finished"] = True
                    await _send(ws, {"type": "case_finished", "result": "🏆 ДЕЛО РАСКРЫТО! Ты самостоятельно раскрыл это дело.", "solution": case["solution"]})
                else:
                    room["wrong_guesses"] += 1
                    if room["wrong_guesses"] >= 3:
                        room["finished"] = True
                        await _send(ws, {"type": "case_finished", "result": "Попытки закончились. Дело осталось нераскрытым.", "solution": case["solution"]})
                    else:
                        await _send(ws, {"type": "vote_wrong", "result": f"Это не тот подозреваемый. Осталось попыток: {3 - room['wrong_guesses']}."})
    finally:
        room["players"].pop(guest_id, None)
        room["last_active"] = time.time()
    return ws


def _telegram_user(init_data):
    if not BOT_TOKEN or not init_data:
        return None
    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", "")
    if not received_hash:
        return None
    try:
        auth_date = int(values.get("auth_date", "0"))
    except (TypeError, ValueError):
        return None
    if not auth_date or time.time() - auth_date > 86400 or auth_date > time.time() + 60:
        return None
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        return None
    try:
        user = json.loads(values.get("user", "{}"))
        return {"id": int(user["id"]), "name": str(user.get("first_name") or "Детектив")[:40]}
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def _detective_game(game_id, user_id):
    import detective
    game = detective._load(game_id)
    if not game or game.get("status") != "playing" or user_id not in [int(x) for x in game.get("players", [])]:
        return None
    return game


async def detective3d_page(request):
    page = BASE_DIR / "detective3d.html"
    if not page.exists():
        raise web.HTTPNotFound(text="3D mini app is not deployed")
    response = web.FileResponse(page)
    response.headers["Cache-Control"] = "no-store"
    return response


async def _send(ws, payload):
    if not ws.closed:
        await ws.send_json(payload)


async def _broadcast(room):
    players = []
    for player_id, player in room["players"].items():
        players.append({
            "id": player_id,
            "name": player["name"],
            "x": player["x"],
            "z": player["z"],
            "rotation": player["rotation"],
        })
    payload = {"type": "players", "players": players}
    await asyncio.gather(*[_send(p["ws"], payload) for p in room["players"].values()], return_exceptions=True)


async def detective3d_websocket(request):
    if request.query.get("solo") == "1":
        return await _solo_websocket(request)
    game_id = request.query.get("game", "")
    user = _telegram_user(request.query.get("initData", ""))
    if not user:
        raise web.HTTPUnauthorized(text="Открой игру через Telegram.")
    game = _detective_game(game_id, user["id"])
    if not game:
        raise web.HTTPForbidden(text="Ты не участвуешь в этом расследовании или оно уже завершено.")

    room = ROOMS.setdefault(game_id, {
        "players": {},
        "found": set(int(x) for x in game.get("found", [])),
        "clues": game.get("case_id", "museum"),
    })
    lock = ROOM_LOCKS.setdefault(game_id, asyncio.Lock())
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=4096)
    await ws.prepare(request)

    async with lock:
        old = room["players"].get(user["id"])
        if old and old["ws"] is not ws and not old["ws"].closed:
            await old["ws"].close(message=b"Reconnected")
        if old:
            spawn_x, spawn_z, spawn_rotation = old["x"], old["z"], old["rotation"]
        else:
            slot = min(len(room["players"]), 1)
            spawn_x, spawn_z, spawn_rotation = (-5.0 if slot == 0 else 5.0), 6.0, 0.0
        room["players"][user["id"]] = {
            "ws": ws,
            "name": game.get("names", {}).get(str(user["id"]), user["name"]),
            "x": spawn_x,
            "z": spawn_z,
            "rotation": spawn_rotation,
        }
        room["found"].update(int(x) for x in game.get("found", []))
        import detective
        case = detective.CASES[game["case_id"]]
        await _send(ws, {
            "type": "welcome",
            "self": user["id"],
            "title": case["title"],
            "clues": [{"label": item[0], "description": item[1]} for item in case["clues"]],
            "found": sorted(room["found"]),
            "players": [{
                "id": pid, "name": p["name"], "x": p["x"], "z": p["z"], "rotation": p["rotation"]
            } for pid, p in room["players"].items()],
        })
        if len(room["found"]) >= len(case["clues"]):
            await _send(ws, {"type": "case_ready", "suspects": [{"id": item[0], "label": item[1]} for item in case["suspects"]], "proposal": game.get("proposal")})
        await _broadcast(room)

    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
                continue
            try:
                data = json.loads(msg.data)
            except (ValueError, TypeError):
                continue
            action = data.get("type")
            async with lock:
                player = room["players"].get(user["id"])
                if not player or player["ws"] is not ws:
                    break
                if action == "move":
                    try:
                        player["x"] = max(-8.0, min(8.0, float(data.get("x", player["x"]))))
                        player["z"] = max(-8.0, min(8.0, float(data.get("z", player["z"]))))
                        player["rotation"] = float(data.get("rotation", 0.0)) % 6.2832
                    except (ValueError, TypeError):
                        continue
                    await _broadcast(room)
                elif action == "clue":
                    try:
                        index = int(data.get("index", -1))
                    except (ValueError, TypeError):
                        continue
                    if not 0 <= index < len(CLUE_POSITIONS):
                        continue
                    cx, cz = CLUE_POSITIONS[index]
                    if (player["x"] - cx) ** 2 + (player["z"] - cz) ** 2 > 8.0:
                        await _send(ws, {"type": "notice", "text": "Подойди ближе к предмету."})
                        continue
                    if index in room["found"]:
                        await _send(ws, {"type": "notice", "text": "Эту улику уже изучил напарник."})
                        continue
                    game = _detective_game(game_id, user["id"])
                    if not game:
                        await _send(ws, {"type": "notice", "text": "Расследование завершено."})
                        continue
                    room["found"].add(index)
                    game.setdefault("found", []).append(index)
                    case = __import__("detective").CASES[game["case_id"]]
                    if len(game["found"]) >= len(case["clues"]):
                        game["phase"] = "vote"
                        game["proposal"] = None
                    __import__("detective")._save(game_id, game)
                    detective_module = __import__("detective")
                    if detective_module._bot:
                        await detective_module._refresh_panels(detective_module._bot, game_id, game)
                    await asyncio.gather(*[
                        _send(p["ws"], {
                            "type": "clue_found",
                            "index": index,
                            "label": case["clues"][index][0],
                            "description": case["clues"][index][1],
                            "found": sorted(room["found"]),
                        }) for p in room["players"].values()
                    ], return_exceptions=True)
                    if len(room["found"]) >= len(case["clues"]):
                        await asyncio.gather(*[
                            _send(p["ws"], {"type": "case_ready", "suspects": [{"id": item[0], "label": item[1]} for item in case["suspects"]], "proposal": None})
                            for p in room["players"].values()
                        ], return_exceptions=True)
                elif action == "accuse":
                    game = _detective_game(game_id, user["id"])
                    if not game:
                        await _send(ws, {"type": "notice", "text": "Расследование завершено."})
                        continue
                    case = __import__("detective").CASES[game["case_id"]]
                    if len(set(game.get("found", []))) < len(case["clues"]):
                        await _send(ws, {"type": "notice", "text": "Сначала найдите все улики."})
                        continue
                    suspect_id = str(data.get("suspect", ""))
                    if suspect_id not in {item[0] for item in case["suspects"]} or game.get("proposal"):
                        continue
                    game["proposal"] = {"suspect": suspect_id, "by": user["id"]}
                    __import__("detective")._save(game_id, game)
                    proposal = {"suspect": suspect_id, "by": user["id"], "label": next(item[1] for item in case["suspects"] if item[0] == suspect_id)}
                    await asyncio.gather(*[_send(p["ws"], {"type": "vote_state", "proposal": proposal, "self": pid}) for pid, p in room["players"].items()], return_exceptions=True)
                elif action == "confirm_accusation":
                    game = _detective_game(game_id, user["id"])
                    proposal = game.get("proposal") if game else None
                    if not game or not proposal or proposal.get("by") == user["id"]:
                        await _send(ws, {"type": "notice", "text": "Подтвердить версию должен напарник."})
                        continue
                    case = __import__("detective").CASES[game["case_id"]]
                    suspect_id = proposal["suspect"]
                    suspect = next((item for item in case["suspects"] if item[0] == suspect_id), None)
                    if suspect_id == case["answer"]:
                        game["status"] = "finished"; game["phase"] = "finished"
                        game["result"] = f"🏆 ДЕЛО РАСКРЫТО! Вы вместе определили: {suspect[1]}."
                        game["solution"] = case["solution"]; result_type = "case_finished"
                    else:
                        game["wrong_guesses"] = int(game.get("wrong_guesses", 0)) + 1
                        game["proposal"] = None
                        if game["wrong_guesses"] >= 3:
                            game["status"] = "finished"; game["phase"] = "finished"
                            game["result"] = "🗃 Дело осталось нераскрытым. Попытки закончились."
                            game["solution"] = case["solution"]; result_type = "case_finished"
                        else:
                            result_type = "vote_wrong"
                    __import__("detective")._save(game_id, game)
                    module = __import__("detective")
                    if module._bot: await module._refresh_panels(module._bot, game_id, game)
                    payload = {"type": result_type, "result": game.get("result") if result_type == "case_finished" else f"❌ Версия не подтвердилась. Осталось попыток: {3 - game['wrong_guesses']}.", "solution": game.get("solution") if result_type == "case_finished" else ""}
                    await asyncio.gather(*[_send(p["ws"], payload) for p in room["players"].values()], return_exceptions=True)
    finally:
        async with lock:
            player = room["players"].get(user["id"])
            if player and player["ws"] is ws:
                room["players"].pop(user["id"], None)
                await _broadcast(room)
    return ws


def setup_detective3d(app):
    app.router.add_get("/detective3d", detective3d_page)
    app.router.add_get("/detective3d/", detective3d_page)
    app.router.add_get("/detective3d/ws", detective3d_websocket)
