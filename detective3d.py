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
        slot = len(room["players"])
        room["players"][user["id"]] = {
            "ws": ws,
            "name": game.get("names", {}).get(str(user["id"]), user["name"]),
            "x": -5.0 + slot * 10.0,
            "z": 6.0,
            "rotation": 0.0,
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
