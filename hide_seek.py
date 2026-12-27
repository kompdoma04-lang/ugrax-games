"""Standalone multiplayer hide-and-seek mode for UGRAX Games."""
import asyncio
import secrets
import time
from pathlib import Path
from aiohttp import WSMsgType, web

BASE = Path(__file__).resolve().parent
ROOMS = {}
LOCKS = {}
TTL = 3 * 60 * 60
MAX_PLAYERS = 8

def _id(n=6):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))

def _room(room_id):
    return ROOMS.get(room_id)

def _snapshot(room, viewer):
    now = time.time()
    players = []
    me = next((p for p in room["players"] if p["id"] == viewer), None)
    for p in room["players"]:
        if p["id"] == viewer:
            continue
        if room["phase"] == "round" and me and me["role"] == "seeker" and p["role"] == "hider":
            if (p["x"]-me["x"])**2 + (p["z"]-me["z"])**2 > 100:
                continue
        players.append({"id":p["id"],"name":p["name"],"x":p["x"],"z":p["z"],"yaw":p["yaw"],"role":p["role"],"caught":p["caught"]})
    remaining = max(0, int(room["deadline"]-now)) if room["deadline"] else 0
    return {"type":"state","room":room["id"],"phase":room["phase"],"remaining":remaining,
        "you":{"id":me["id"],"role":me["role"],"caught":me["caught"],"x":me["x"],"z":me["z"],"yaw":me["yaw"]} if me else None,
        "players":players,"count":len(room["players"]),"max":MAX_PLAYERS,
        "host":room["host"],"message":room.get("message",""),
        "hiders_left":sum(1 for p in room["players"] if p["role"]=="hider" and not p["caught"])}

async def _send(ws, data):
    if ws and not ws.closed:
        try: await ws.send_json(data)
        except Exception: pass

async def _broadcast(room):
    for p in list(room["players"]):
        await _send(p.get("ws"), _snapshot(room,p["id"]))

async def _tick(room_id):
    while room_id in ROOMS:
        await asyncio.sleep(.2)
        room=ROOMS.get(room_id)
        if not room: return
        async with LOCKS[room_id]:
            if room["phase"] == "hide" and time.time() >= room["deadline"]:
                room["phase"]="round"; room["deadline"]=time.time()+120
                room["message"]="Ищущий вышел! Прячьтесь и не попадитесь."
            elif room["phase"] == "round":
                if room["deadline"] and time.time() >= room["deadline"]:
                    room["phase"]="finished"; room["message"]="Время вышло! Прятавшиеся победили."
                elif not any(p["role"]=="hider" and not p["caught"] for p in room["players"]):
                    room["phase"]="finished"; room["message"]="Всех нашли! Ищущий победил."
            await _broadcast(room)

async def _page(request):
    return web.FileResponse(BASE/"hide_seek.html")

async def _ws_handler(request):
    ws=web.WebSocketResponse(heartbeat=25,max_msg_size=8192)
    await ws.prepare(request)
    room_id=None; pid=None
    async for msg in ws:
        if msg.type != WSMsgType.TEXT: continue
        try: d=await msg.json()
        except Exception: continue
        action=d.get("action")
        name=str(d.get("name","Игрок")).strip()[:24] or "Игрок"
        if action=="create":
            room_id=_id()
            while room_id in ROOMS: room_id=_id()
            pid=secrets.token_hex(6)
            room={"id":room_id,"host":pid,"players":[],"phase":"lobby","deadline":0,"message":"Ожидаем игроков."}
            room["players"].append({"id":pid,"name":name,"ws":ws,"x":0.0,"z":0.0,"yaw":0.0,"role":"hider","caught":False})
            ROOMS[room_id]=room; LOCKS[room_id]=asyncio.Lock()
            await _send(ws,{"type":"joined","id":room_id,"you":pid})
            await _broadcast(room)
        elif action=="join":
            rid=str(d.get("room","")).upper()
            room=ROOMS.get(rid)
            if not room or room["phase"]!="lobby" or len(room["players"])>=MAX_PLAYERS:
                await _send(ws,{"type":"error","message":"Комната не найдена, уже началась или заполнена."}); continue
            room_id=rid; pid=secrets.token_hex(6)
            room["players"].append({"id":pid,"name":name,"ws":ws,"x":secrets.choice([-5,5]),"z":secrets.choice([-5,5]),"yaw":0.0,"role":"hider","caught":False})
            await _send(ws,{"type":"joined","id":room_id,"you":pid})
            await _broadcast(room)
        elif action=="start" and room_id in ROOMS:
            room=ROOMS[room_id]
            async with LOCKS[room_id]:
                if room["host"]!=pid: await _send(ws,{"type":"error","message":"Начать может только создатель комнаты."}); continue
                if len(room["players"])<2: await _send(ws,{"type":"error","message":"Нужно хотя бы 2 игрока."}); continue
                seeker=secrets.choice(room["players"])
                for p in room["players"]:
                    p["role"]="seeker" if p is seeker else "hider"; p["caught"]=False
                    p["x"]=secrets.choice([-13,-9,9,13]); p["z"]=secrets.choice([-13,-9,9,13])
                room["phase"]="hide"; room["deadline"]=time.time()+15
                room["message"]="У прячущихся есть 15 секунд, чтобы найти укрытие."
                if not room.get("task") or room["task"].done(): room["task"]=asyncio.create_task(_tick(room_id))
                await _broadcast(room)
        elif action=="move" and room_id in ROOMS:
            room=ROOMS[room_id]; p=next((x for x in room["players"] if x["id"]==pid),None)
            if not p or room["phase"] not in ("hide","round") or p["caught"]: continue
            try:
                x=max(-23,min(23,float(d.get("x",p["x"])))); z=max(-23,min(23,float(d.get("z",p["z"]))))
                p["x"]=x; p["z"]=z; p["yaw"]=float(d.get("yaw",p["yaw"]))
            except (TypeError,ValueError): continue
            if room["phase"]=="round" and p["role"]=="seeker":
                for target in room["players"]:
                    if target["role"]=="hider" and not target["caught"] and (target["x"]-x)**2+(target["z"]-z)**2<2.8:
                        target["caught"]=True; room["message"]=f'{target["name"]} пойман!'
            room["last_active"]=time.time()
        elif action=="leave" and room_id in ROOMS:
            break
    if room_id in ROOMS:
        room=ROOMS[room_id]
        room["players"]=[p for p in room["players"] if p["id"]!=pid]
        if not room["players"]:
            task=room.get("task")
            if task: task.cancel()
            ROOMS.pop(room_id,None); LOCKS.pop(room_id,None)
        else:
            if room["host"]==pid: room["host"]=room["players"][0]["id"]
            await _broadcast(room)
    return ws

def setup_hide_seek(app):
    app.router.add_get("/hide-seek",_page)
    app.router.add_get("/hide-seek/",_page)
    app.router.add_get("/hide-seek/ws",_ws_handler)
