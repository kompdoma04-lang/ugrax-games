"""Server-side territory capture rules for UGRAX Games.

The game uses a small grid so the authoritative server can validate movement,
trail collisions and captured areas while clients render the board smoothly.
"""

from collections import deque


WIDTH = 72
HEIGHT = 42
START_RADIUS_X = 4
START_RADIUS_Y = 3


class TerritoryRuleError(ValueError):
    """Raised when a territory-game input is invalid."""


def create_state(player_ids: list[str]) -> dict:
    if not isinstance(player_ids, list) or not 1 <= len(player_ids) <= 2:
        raise TerritoryRuleError("Для захвата территории нужно от 1 до 2 игроков.")
    if any(not isinstance(pid, str) or not pid for pid in player_ids):
        raise TerritoryRuleError("Не удалось определить игроков комнаты.")
    if len(set(player_ids)) != len(player_ids):
        raise TerritoryRuleError("В комнате обнаружены повторяющиеся игроки.")

    if len(player_ids) == 1:
        first = player_ids[0]
        heads = {first: {"x": WIDTH // 2, "y": HEIGHT // 2}}
    else:
        first, second = player_ids
        heads = {
            first: {"x": 12, "y": HEIGHT // 2},
            second: {"x": WIDTH - 13, "y": HEIGHT // 2},
        }
    cells = [0] * (WIDTH * HEIGHT)

    for seat, pid in enumerate(player_ids):
        head = heads[pid]
        owner = seat + 1
        for y in range(head["y"] - START_RADIUS_Y, head["y"] + START_RADIUS_Y + 1):
            for x in range(head["x"] - START_RADIUS_X, head["x"] + START_RADIUS_X + 1):
                cells[y * WIDTH + x] = owner

    return {
        "phase": "play",
        "width": WIDTH,
        "height": HEIGHT,
        "order": list(player_ids),
        "cells": cells,
        "heads": heads,
        "directions": {pid: [0, 0] for pid in player_ids},
        "trails": {pid: [] for pid in player_ids},
        "alive": {pid: True for pid in player_ids},
        "tick": 0,
        "map_version": 0,
        "last_message": (
            "Одиночная тренировка: расширяй свою территорию."
            if len(player_ids) == 1
            else "Арена началась! Выезжай со своей территории и замыкай контур."
        ),
    }


def set_direction(state: dict, player_id: str, dx: int, dy: int) -> bool:
    order = state.get("order")
    if not isinstance(order, list) or player_id not in order:
        raise TerritoryRuleError("Ты не участвуешь в этой игре.")
    if state.get("phase") != "play" or not state.get("alive", {}).get(player_id):
        return False
    if type(dx) is not int or type(dy) is not int or (dx, dy) not in {
        (-1, 0), (1, 0), (0, -1), (0, 1)
    }:
        raise TerritoryRuleError("Некорректное направление движения.")

    current = state.get("directions", {}).get(player_id, [0, 0])
    if dx == -current[0] and dy == -current[1]:
        return False

    state["directions"][player_id] = [dx, dy]
    return True


def _index(x: int, y: int, width: int) -> int:
    return y * width + x


def _capture_area(state: dict, player_id: str) -> int:
    width = state["width"]
    height = state["height"]
    cells = state["cells"]
    seat = state["order"].index(player_id)
    owner = seat + 1
    trail = state["trails"][player_id]
    if not trail:
        return 0

    # Owned cells and the new trail form the closed boundary.
    blocked = {index for index, value in enumerate(cells) if value == owner}
    blocked.update(trail)

    # Flood-fill from every unblocked edge cell. Everything not reached is
    # inside the loop and becomes the player's new territory.
    outside = set()
    queue = deque()

    def add_edge(index: int) -> None:
        if index not in blocked and index not in outside:
            outside.add(index)
            queue.append(index)

    for x in range(width):
        add_edge(_index(x, 0, width))
        add_edge(_index(x, height - 1, width))
    for y in range(height):
        add_edge(_index(0, y, width))
        add_edge(_index(width - 1, y, width))

    while queue:
        current = queue.popleft()
        x = current % width
        y = current // width
        if x > 0:
            add_edge(current - 1)
        if x + 1 < width:
            add_edge(current + 1)
        if y > 0:
            add_edge(current - width)
        if y + 1 < height:
            add_edge(current + width)

    captured = {
        index for index in range(width * height)
        if index not in outside and index not in blocked
    }
    claimed = captured | set(trail)

    for index in claimed:
        cells[index] = owner

    # Capturing an exposed head or cutting through an opponent's trail
    # eliminates that opponent.
    for other_id in state["order"]:
        if other_id == player_id or not state["alive"].get(other_id):
            continue
        head = state["heads"][other_id]
        head_index = _index(head["x"], head["y"], width)
        other_trail = state["trails"][other_id]
        if head_index in claimed or any(index in claimed for index in other_trail):
            state["alive"][other_id] = False
            state["trails"][other_id] = []

    state["trails"][player_id] = []
    return len(claimed)


def step(state: dict) -> dict:
    """Advance both players by one server tick and resolve collisions."""
    if state.get("phase") != "play":
        return {"finished": True, "winner": None, "draw": False}

    width = state["width"]
    height = state["height"]
    order = state["order"]
    heads = state["heads"]
    trails = state["trails"]
    alive = state["alive"]
    cells = state["cells"]
    next_positions = {}

    for player_id in order:
        if not alive.get(player_id):
            continue
        head = heads[player_id]
        direction = state["directions"].get(player_id, [0, 0])
        if direction == [0, 0]:
            continue
        dx, dy = direction
        nx = head["x"] + dx
        ny = head["y"] + dy

        # The arena edges bounce the player back into the field.
        # Touching a wall is not a knockout and does not erase the trail.
        if nx < 0 or nx >= width:
            dx = -dx
        if ny < 0 or ny >= height:
            dy = -dy
        if [dx, dy] != direction:
            state["directions"][player_id] = [dx, dy]
        nx = head["x"] + dx
        ny = head["y"] + dy

        target = _index(nx, ny, width)
        if target in trails[player_id]:
            alive[player_id] = False
            trails[player_id] = []
            continue

        next_positions[player_id] = (nx, ny)

    died_this_tick = any(not alive.get(pid) for pid in order)
    if not next_positions and not died_this_tick:
        return {"finished": False, "winner": None, "draw": False, "changed": False}

    # Resolve head collisions using final positions. This also handles a
    # player running into an opponent who has not started moving yet.
    if len(order) == 2:
        first, second = order
        if alive.get(first) and alive.get(second):
            first_old = (heads[first]["x"], heads[first]["y"])
            second_old = (heads[second]["x"], heads[second]["y"])
            first_next = next_positions.get(first, first_old)
            second_next = next_positions.get(second, second_old)
            same_cell = first_next == second_next
            head_swap = (
                first in next_positions and second in next_positions
                and first_next == second_old and second_next == first_old
            )
            if same_cell or head_swap:
                alive[first] = False
                alive[second] = False
                trails[first] = []
                trails[second] = []

    # Resolve trail cuts simultaneously, so message order cannot decide
    # who survives when both heads reach the opponent's trail on the same tick.
    trail_cut = set()
    for player_id, (nx, ny) in next_positions.items():
        if not alive.get(player_id):
            continue
        target = _index(nx, ny, width)
        for other_id in order:
            if other_id != player_id and alive.get(other_id) and target in trails[other_id]:
                trail_cut.add(other_id)
    for player_id in trail_cut:
        alive[player_id] = False
        trails[player_id] = []

    captured_total = 0
    for player_id, (nx, ny) in next_positions.items():
        if not alive.get(player_id):
            continue

        heads[player_id] = {"x": nx, "y": ny}
        target = _index(nx, ny, width)
        owner = order.index(player_id) + 1

        if cells[target] == owner:
            if trails[player_id]:
                captured_total += _capture_area(state, player_id)
        else:
            trail = trails[player_id]
            if not trail or trail[-1] != target:
                trail.append(target)

    state["tick"] = int(state.get("tick", 0)) + 1

    if captured_total:
        state["map_version"] = int(state.get("map_version", 0)) + 1
        state["last_message"] = f"Захвачено клеток: {captured_total}."

    survivors = [pid for pid in order if alive.get(pid)]
    if len(order) > 1 and len(survivors) <= 1:
        state["phase"] = "finished"
        if survivors:
            winner = survivors[0]
            state["last_message"] = "Арена захвачена! Победитель определён."
            return {"finished": True, "winner": winner, "draw": False}
        state["last_message"] = "Оба игрока выбыли. Ничья!"
        return {"finished": True, "winner": None, "draw": True}
    if len(order) == 1 and not survivors:
        state["phase"] = "finished"
        state["last_message"] = "Тренировка завершена: ты выбыл."
        return {"finished": True, "winner": None, "draw": True}

    return {"finished": False, "winner": None, "draw": False, "changed": True}
