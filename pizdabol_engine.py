"""Server-authoritative implementation of the UGRAX Pizdabol bluff card game."""
from __future__ import annotations

import secrets

RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
SUITS = ["clubs", "diamonds", "hearts", "spades"]
SUIT_SYMBOLS = {"clubs": "♣", "diamonds": "♦", "hearts": "♥", "spades": "♠"}
CARD_BY_ID = {
    f"{rank}_{suit}": {
        "id": f"{rank}_{suit}", "rank": rank, "suit": suit,
        "symbol": SUIT_SYMBOLS[suit], "red": suit in {"diamonds", "hearts"},
    }
    for rank in RANKS for suit in SUITS
}
RANK_INDEX = {rank: index for index, rank in enumerate(RANKS)}


def next_rank(rank: str) -> str:
    return RANKS[(RANK_INDEX.get(rank, -1) + 1) % len(RANKS)]


def card_details(card_ids: list[str]) -> list[dict]:
    return [dict(CARD_BY_ID[card_id]) for card_id in card_ids if card_id in CARD_BY_ID]


def create_state(player_ids: list[str]) -> dict:
    if not isinstance(player_ids, list) or not 2 <= len(player_ids) <= 6:
        raise ValueError("Для «Пиздабола» нужно от 2 до 6 игроков.")
    if len(set(player_ids)) != len(player_ids) or any(not isinstance(pid, str) or not pid for pid in player_ids):
        raise ValueError("Не удалось определить участников партии.")
    order = list(player_ids)
    rng = secrets.SystemRandom()
    rng.shuffle(order)
    deck = list(CARD_BY_ID)
    rng.shuffle(deck)
    hands = {pid: [] for pid in order}
    for index, card_id in enumerate(deck):
        hands[order[index % len(order)]].append(card_id)
    for hand in hands.values():
        hand.sort(key=lambda card_id: (RANK_INDEX[CARD_BY_ID[card_id]["rank"]], SUITS.index(CARD_BY_ID[card_id]["suit"])))
    return {
        "phase": "play", "order": order, "hands": hands,
        "turn": order[0], "required_rank": RANKS[0],
        "pile": [], "pile_count": 0, "last_play": None,
        "last_reveal": None, "last_result": None, "winner": None,
    }


def handle_action(state: dict, player_id: str, action: str, data: dict):
    if state.get("phase") == "finished":
        return "Партия уже завершена."
    if action not in {"pizdabol_play", "pizdabol_believe", "pizdabol_challenge"}:
        return "Неизвестный ход."
    if player_id not in state.get("hands", {}):
        return "Ты не участвуешь в этой партии."

    phase = state.get("phase")
    if phase == "play":
        if action != "pizdabol_play":
            return "Сейчас нужно выложить карты."
        if state.get("turn") != player_id:
            return "Сейчас ход другого игрока."
        raw_ids = data.get("card_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            return "Выбери хотя бы одну карту."
        if any(not isinstance(card_id, str) for card_id in raw_ids):
            return "Проверь выбранные карты."
        if len(raw_ids) > len(state["hands"][player_id]) or len(raw_ids) != len(set(raw_ids)):
            return "Проверь выбранные карты."
        hand = state["hands"][player_id]
        if any(card_id not in hand for card_id in raw_ids):
            return "Одна из выбранных карт уже не в руке."
        chosen = list(raw_ids)
        selected = set(chosen)
        state["hands"][player_id] = [card_id for card_id in hand if card_id not in selected]
        play = {
            "player_id": player_id, "card_ids": chosen,
            "count": len(chosen), "claimed_rank": state.get("required_rank", RANKS[0]),
        }
        state.setdefault("pile", []).append(play)
        state["pile_count"] = sum(len(item.get("card_ids", [])) for item in state["pile"])
        state["last_play"] = play
        state["last_reveal"] = None
        state["last_result"] = None
        order = state["order"]
        state["turn"] = order[(order.index(player_id) + 1) % len(order)]
        state["phase"] = "challenge"
        return None

    if phase == "challenge":
        if state.get("turn") != player_id:
            return "Сейчас решение за другим игроком."
        last_play = state.get("last_play") or {}
        actor_id = last_play.get("player_id")
        if not actor_id:
            return "Не найден последний ход."
        if action == "pizdabol_believe":
            state["required_rank"] = next_rank(state.get("required_rank", RANKS[0]))
            state["phase"] = "play"
            state["turn"] = player_id
            state["last_result"] = {"kind": "believed", "player_id": actor_id, "by": player_id}
            if not state["hands"].get(actor_id):
                state["phase"] = "finished"
                state["winner"] = actor_id
                return {"winner": actor_id, "text": "Все поверили последнему ходу. Игрок избавился от всех карт!"}
            return None

        if action == "pizdabol_challenge":
            played_ids = list(last_play.get("card_ids", []))
            if not played_ids or any(card_id not in CARD_BY_ID for card_id in played_ids):
                return "Не удалось проверить карты."
            claimed_rank = last_play.get("claimed_rank")
            truthful = all(CARD_BY_ID[card_id]["rank"] == claimed_rank for card_id in played_ids)
            taker_id = player_id if truthful else actor_id
            collected = [
                card_id for item in state.get("pile", [])
                for card_id in item.get("card_ids", []) if card_id in CARD_BY_ID
            ]
            if not collected:
                return "На столе нет карт для проверки."
            state["hands"][taker_id].extend(collected)
            state["hands"][taker_id].sort(
                key=lambda card_id: (RANK_INDEX[CARD_BY_ID[card_id]["rank"]], SUITS.index(CARD_BY_ID[card_id]["suit"]))
            )
            state["last_reveal"] = {
                "cards": card_details(played_ids), "claimed_rank": claimed_rank,
                "truthful": truthful, "challenger_id": player_id,
                "player_id": actor_id, "taken_by": taker_id,
            }
            state["last_result"] = {
                "kind": "challenge", "truthful": truthful,
                "challenger_id": player_id, "player_id": actor_id,
                "taken_by": taker_id, "card_count": len(collected),
            }
            state["pile"] = []
            state["pile_count"] = 0
            state["last_play"] = None
            state["required_rank"] = RANKS[0]
            state["phase"] = "play"
            state["turn"] = taker_id
            if truthful and not state["hands"].get(actor_id):
                state["phase"] = "finished"
                state["winner"] = actor_id
                return {"winner": actor_id, "text": "Блеф не подтвердился: игрок честно выложил последние карты и победил!"}
            return None

    return "Этот ход сейчас недоступен."


def safe_state(raw: dict, player_id: str) -> dict:
    state = dict(raw)
    hands = raw.get("hands", {})
    state.pop("hands", None)
    state["my_hand"] = card_details(list(hands.get(player_id, [])))
    state["hand_counts"] = {pid: len(hand) for pid, hand in hands.items()}
    state["pile"] = [
        {"player_id": item.get("player_id"), "count": len(item.get("card_ids", [])), "claimed_rank": item.get("claimed_rank")}
        for item in raw.get("pile", [])
    ]
    last_play = raw.get("last_play")
    state["last_play"] = ({
        "player_id": last_play.get("player_id"),
        "count": len(last_play.get("card_ids", [])),
        "claimed_rank": last_play.get("claimed_rank"),
    } if isinstance(last_play, dict) else None)
    state["my_turn"] = raw.get("turn") == player_id
    return state
