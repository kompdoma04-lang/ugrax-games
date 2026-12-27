"""Authoritative rules engine for UGRAX Games Ludo.

The browser only renders the board and sends actions. All dice rolls,
legal-move checks, captures and win detection happen in this module.
"""

from __future__ import annotations

import secrets


TRACK_LENGTH = 52
HOME_LANE_LENGTH = 6
FINISH_STEP = 57
TOKENS_PER_PLAYER = 4
MIN_PLAYERS = 2
MAX_PLAYERS = 4
SAFE_TRACK_CELLS = frozenset({0, 13, 26, 39})


class LudoRuleError(ValueError):
    """Raised when a player requests an illegal Ludo action."""


def create_state(player_ids: list[str]) -> dict:
    """Create a fresh, server-authoritative Ludo match state."""
    if not isinstance(player_ids, list) or not MIN_PLAYERS <= len(player_ids) <= MAX_PLAYERS:
        raise LudoRuleError("Для игры в Лудо нужно от 2 до 4 игроков.")
    if any(not isinstance(pid, str) or not pid for pid in player_ids):
        raise LudoRuleError("Не удалось определить игроков комнаты.")
    if len(set(player_ids)) != len(player_ids):
        raise LudoRuleError("В комнате обнаружены повторяющиеся игроки.")

    order = list(player_ids)
    return {
        "phase": "play",
        "order": order,
        "turn": order[0],
        "dice": None,
        "tokens": {pid: [-1] * TOKENS_PER_PLAYER for pid in order},
        "last_message": "Игра началась. Первый игрок бросает кубик.",
        "last_roll": None,
        "roll_id": 0,
        "turn_number": 1,
        "last_move": None,
    }


def _player_seat(state: dict, player_id: str) -> int:
    order = state.get("order")
    if not isinstance(order, list) or player_id not in order:
        raise LudoRuleError("Ты не участвуешь в этой партии.")
    return order.index(player_id)


def _token_positions(state: dict, player_id: str) -> list[int]:
    tokens = state.get("tokens")
    if not isinstance(tokens, dict):
        raise LudoRuleError("Состояние фишек повреждено.")
    positions = tokens.get(player_id)
    if not isinstance(positions, list) or len(positions) != TOKENS_PER_PLAYER:
        raise LudoRuleError("Не удалось прочитать фишки игрока.")
    if any(type(position) is not int or not -1 <= position <= FINISH_STEP for position in positions):
        raise LudoRuleError("Обнаружена некорректная позиция фишки.")
    return positions


def legal_tokens(state: dict, player_id: str) -> list[int]:
    """Return indexes of all tokens the player may move for the current die."""
    if state.get("phase") != "play" or state.get("turn") != player_id:
        return []

    dice = state.get("dice")
    if type(dice) is not int or not 1 <= dice <= 6:
        return []

    positions = _token_positions(state, player_id)
    moves = []
    for index, position in enumerate(positions):
        if position == -1:
            if dice == 6:
                moves.append(index)
        elif 0 <= position < FINISH_STEP and position + dice <= FINISH_STEP:
            moves.append(index)
    return moves


def _advance_turn(state: dict) -> None:
    order = state.get("order", [])
    if not order:
        raise LudoRuleError("В партии нет игроков.")
    current = state.get("turn")
    try:
        index = order.index(current)
    except ValueError:
        index = -1
    state["turn"] = order[(index + 1) % len(order)]
    state["turn_number"] = int(state.get("turn_number", 1)) + 1


def roll_dice(state: dict, player_id: str) -> dict:
    """Roll a secure random six-sided die and resolve a forced pass."""
    _player_seat(state, player_id)
    if state.get("phase") != "play":
        raise LudoRuleError("Эта партия сейчас не принимает ходы.")
    if state.get("turn") != player_id:
        raise LudoRuleError("Сейчас ход другого игрока.")
    if state.get("dice") is not None:
        raise LudoRuleError("Сначала передвинь выбранную фишку.")

    dice = secrets.randbelow(6) + 1
    state["dice"] = dice
    state["last_roll"] = dice
    state["roll_id"] = int(state.get("roll_id", 0)) + 1

    available = legal_tokens(state, player_id)
    if not available:
        state["dice"] = None
        state["last_message"] = (
            f"Выпало {dice}. Подходящих ходов нет — ход переходит дальше."
        )
        _advance_turn(state)
        return {"dice": dice, "legal_tokens": [], "passed": True}

    state["last_message"] = (
        f"Выпало {dice}. Выбери одну из подсвеченных фишек."
    )
    return {"dice": dice, "legal_tokens": available, "passed": False}


def _track_cell(seat: int, relative_position: int) -> int:
    return (seat * 13 + relative_position) % TRACK_LENGTH


def move_token(state: dict, player_id: str, token_index: int) -> dict:
    """Move one legal token, capture exposed opponents and detect a win."""
    seat = _player_seat(state, player_id)
    if state.get("phase") != "play":
        raise LudoRuleError("Эта партия уже завершена.")
    if state.get("turn") != player_id:
        raise LudoRuleError("Сейчас ход другого игрока.")
    if type(token_index) is not int or not 0 <= token_index < TOKENS_PER_PLAYER:
        raise LudoRuleError("Не удалось определить фишку.")

    dice = state.get("dice")
    if type(dice) is not int or not 1 <= dice <= 6:
        raise LudoRuleError("Сначала брось кубик.")

    available = legal_tokens(state, player_id)
    if token_index not in available:
        raise LudoRuleError("Этой фишкой сейчас нельзя ходить.")

    positions = _token_positions(state, player_id)
    old_position = positions[token_index]
    new_position = 0 if old_position == -1 else old_position + dice
    positions[token_index] = new_position

    captured = []
    landing_cell = None

    # Only tokens on the shared outer track can be captured.
    # Start squares are safe; home-lane and finished tokens are protected.
    if 0 <= new_position < TRACK_LENGTH:
        landing_cell = _track_cell(seat, new_position)
        if landing_cell not in SAFE_TRACK_CELLS:
            for other_seat, other_id in enumerate(state.get("order", [])):
                if other_id == player_id:
                    continue
                other_positions = _token_positions(state, other_id)
                for other_index, other_position in enumerate(other_positions):
                    if (
                        0 <= other_position < TRACK_LENGTH
                        and _track_cell(other_seat, other_position) == landing_cell
                    ):
                        other_positions[other_index] = -1
                        captured.append({"player_id": other_id, "token": other_index})

    won = all(position == FINISH_STEP for position in positions)
    extra_turn = dice == 6 and not won

    move_id = f"{state.get('turn_number', 1)}-{state.get('roll_id', 0)}-{token_index}"
    state["last_move"] = {
        "move_id": move_id,
        "player_id": player_id,
        "token": token_index,
        "from": old_position,
        "to": new_position,
        "dice": dice,
        "captured": len(captured),
    }
    state["dice"] = None

    if won:
        state["last_message"] = "Все четыре фишки добрались до финиша. Победа!"
    elif extra_turn:
        capture_note = f" Сбито фишек: {len(captured)}." if captured else ""
        state["last_message"] = "Шестёрка! Ты ходишь ещё раз." + capture_note
    else:
        suffix = f" Сбито фишек: {len(captured)}." if captured else ""
        state["last_message"] = f"Фишка передвинута.{suffix}"
        _advance_turn(state)

    return {
        "from": old_position,
        "to": new_position,
        "dice": dice,
        "captured": captured,
        "won": won,
        "extra_turn": extra_turn,
        "landing_cell": landing_cell,
    }
