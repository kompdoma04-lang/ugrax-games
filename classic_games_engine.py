"""Server-authoritative rules for classic 2–4 player UGRAX games.

Games: chess, checkers, dominoes and dots-and-boxes.
The existing Ludo engine remains separate.
"""
from __future__ import annotations

import copy
import secrets


DUEL_GAMES = {"chess", "checkers"}
GROUP_GAMES = {"dominoes", "dots"}
CLASSIC_GAMES = DUEL_GAMES | GROUP_GAMES
GAME_CAPACITIES = {"chess": 2, "checkers": 2, "dominoes": 4, "dots": 4, "ludo": 4}


def create_state(game: str, player_ids: list[str]) -> dict:
    if game not in CLASSIC_GAMES:
        raise ValueError("Неизвестная классическая игра.")
    minimum = 2
    maximum = GAME_CAPACITIES[game]
    if not isinstance(player_ids, list) or not minimum <= len(player_ids) <= maximum:
        raise ValueError(f"Для этой игры нужно от {minimum} до {maximum} игроков.")
    if any(not isinstance(pid, str) or not pid for pid in player_ids) or len(set(player_ids)) != len(player_ids):
        raise ValueError("Не удалось определить игроков комнаты.")

    if game == "chess":
        board = [
            list("rnbqkbnr"),
            list("pppppppp"),
            [None] * 8, [None] * 8, [None] * 8, [None] * 8,
            list("PPPPPPPP"),
            list("RNBQKBNR"),
        ]
        return {
            "phase": "play", "order": list(player_ids), "turn": player_ids[0],
            "color_by_player": {player_ids[0]: "w", player_ids[1]: "b"},
            "board": board, "castling": ["K", "Q", "k", "q"],
            "en_passant": None, "halfmove_clock": 0, "fullmove_number": 1,
            "last_move": None, "check": False,
        }

    if game == "checkers":
        board = [[None for _ in range(8)] for _ in range(8)]
        for row in range(3):
            for col in range(8):
                if (row + col) % 2 == 1:
                    board[row][col] = "b"
        for row in range(5, 8):
            for col in range(8):
                if (row + col) % 2 == 1:
                    board[row][col] = "w"
        return {
            "phase": "play", "order": list(player_ids), "turn": player_ids[0],
            "side_by_player": {player_ids[0]: "w", player_ids[1]: "b"},
            "board": board, "forced_piece": None, "last_move": None,
        }

    if game == "dots":
        return {
            "phase": "play", "order": list(player_ids), "turn": player_ids[0],
            "rows": 5, "cols": 5, "lines": [], "boxes": {},
            "scores": {pid: 0 for pid in player_ids}, "last_line": None,
        }

    rng = secrets.SystemRandom()
    tiles = [[a, b] for a in range(7) for b in range(a, 7)]
    rng.shuffle(tiles)
    per_player = 7 if len(player_ids) == 2 else 5
    hands = {pid: [tiles.pop() for _ in range(per_player)] for pid in player_ids}
    doubles = [(tile[0], pid, tile) for pid, hand in hands.items() for tile in hand if tile[0] == tile[1]]
    if doubles:
        _, starter, opening_tile = max(doubles, key=lambda item: (item[0], -player_ids.index(item[1])))
    else:
        _, starter, opening_tile = max(
            (sum(tile), pid, tile) for pid, hand in hands.items() for tile in hand
        )
    return {
        "phase": "play", "order": list(player_ids), "turn": starter,
        "hands": hands, "draw_pile": tiles, "board": [],
        "left_end": None, "right_end": None, "opening_tile": list(opening_tile),
        "passes": 0, "last_move": None,
    }


def _inside(row: int, col: int) -> bool:
    return 0 <= row < 8 and 0 <= col < 8


def _other(order: list[str], player_id: str) -> str:
    index = order.index(player_id)
    return order[(index + 1) % len(order)]


# Chess

def _chess_white(piece: str | None) -> bool:
    return bool(piece) and piece.isupper()


def _chess_attacked(board: list[list[str | None]], row: int, col: int, by_white: bool) -> bool:
    pawn = "P" if by_white else "p"
    pawn_source_row = row + 1 if by_white else row - 1
    for dc in (-1, 1):
        c = col + dc
        if _inside(pawn_source_row, c) and board[pawn_source_row][c] == pawn:
            return True

    knight = "N" if by_white else "n"
    for dr, dc in ((-2, -1), (-2, 1), (-1, -2), (-1, 2),
                   (1, -2), (1, 2), (2, -1), (2, 1)):
        r, c = row + dr, col + dc
        if _inside(r, c) and board[r][c] == knight:
            return True

    king = "K" if by_white else "k"
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == dc == 0:
                continue
            r, c = row + dr, col + dc
            if _inside(r, c) and board[r][c] == king:
                return True

    directions = (
        (-1, 0, "rq"), (1, 0, "rq"), (0, -1, "rq"), (0, 1, "rq"),
        (-1, -1, "bq"), (-1, 1, "bq"), (1, -1, "bq"), (1, 1, "bq"),
    )
    for dr, dc, allowed in directions:
        r, c = row + dr, col + dc
        distance = 1
        while _inside(r, c):
            piece = board[r][c]
            if piece:
                if _chess_white(piece) == by_white and piece.lower() in allowed:
                    return True
                if distance == 1 and _chess_white(piece) == by_white and piece.lower() == "k":
                    return True
                break
            r += dr
            c += dc
            distance += 1
    return False


def _chess_in_check(board: list[list[str | None]], white: bool) -> bool:
    king = "K" if white else "k"
    for row in range(8):
        for col in range(8):
            if board[row][col] == king:
                return _chess_attacked(board, row, col, not white)
    return True


def _chess_apply_board(board, move, promotion="q"):
    new_board = copy.deepcopy(board)
    fr, fc = move["from"]
    tr, tc = move["to"]
    piece = new_board[fr][fc]
    new_board[fr][fc] = None
    if move.get("en_passant"):
        new_board[fr][tc] = None
    if move.get("castle"):
        if tc == 6:
            new_board[tr][5], new_board[tr][7] = new_board[tr][7], None
        else:
            new_board[tr][3], new_board[tr][0] = new_board[tr][0], None
    if piece and piece.lower() == "p" and tr in (0, 7):
        promoted = promotion if promotion in {"q", "r", "b", "n"} else "q"
        piece = promoted.upper() if piece.isupper() else promoted
    new_board[tr][tc] = piece
    return new_board


def _chess_pseudo_moves(state: dict, player_id: str) -> list[dict]:
    board = state["board"]
    white = state["color_by_player"][player_id] == "w"
    moves = []
    for row in range(8):
        for col in range(8):
            piece = board[row][col]
            if not piece or _chess_white(piece) != white:
                continue
            kind = piece.lower()

            def add(r, c, **extra):
                if not _inside(r, c):
                    return
                target = board[r][c]
                if target and (_chess_white(target) == white or target.lower() == "k"):
                    return
                moves.append({"from": [row, col], "to": [r, c], **extra})

            if kind == "p":
                direction = -1 if white else 1
                start = 6 if white else 1
                next_row = row + direction
                if _inside(next_row, col) and board[next_row][col] is None:
                    add(next_row, col)
                    double_row = row + 2 * direction
                    if row == start and board[double_row][col] is None:
                        add(double_row, col, double=True)
                for dc in (-1, 1):
                    r, c = row + direction, col + dc
                    if not _inside(r, c):
                        continue
                    target = board[r][c]
                    if target and _chess_white(target) != white and target.lower() != "k":
                        add(r, c)
                    elif state.get("en_passant") == [r, c]:
                        add(r, c, en_passant=True)

            elif kind == "n":
                for dr, dc in ((-2, -1), (-2, 1), (-1, -2), (-1, 2),
                               (1, -2), (1, 2), (2, -1), (2, 1)):
                    add(row + dr, col + dc)

            elif kind in {"b", "r", "q"}:
                dirs = []
                if kind in {"b", "q"}:
                    dirs.extend(((-1, -1), (-1, 1), (1, -1), (1, 1)))
                if kind in {"r", "q"}:
                    dirs.extend(((-1, 0), (1, 0), (0, -1), (0, 1)))
                for dr, dc in dirs:
                    r, c = row + dr, col + dc
                    while _inside(r, c):
                        target = board[r][c]
                        if target is None:
                            moves.append({"from": [row, col], "to": [r, c]})
                        else:
                            if _chess_white(target) != white and target.lower() != "k":
                                moves.append({"from": [row, col], "to": [r, c]})
                            break
                        r += dr
                        c += dc

            elif kind == "k":
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == dc == 0:
                            continue
                        add(row + dr, col + dc)
                rights = set(state.get("castling", []))
                enemy = not white
                home_row = 7 if white else 0
                king_right = "K" if white else "k"
                queen_right = "Q" if white else "q"
                if row == home_row and col == 4 and not _chess_in_check(board, white):
                    if king_right in rights and board[home_row][7] == ("R" if white else "r") and all(
                        board[home_row][c] is None for c in (5, 6)
                    ) and not _chess_attacked(board, home_row, 5, enemy) and not _chess_attacked(board, home_row, 6, enemy):
                        moves.append({"from": [row, col], "to": [home_row, 6], "castle": True})
                    if queen_right in rights and board[home_row][0] == ("R" if white else "r") and all(
                        board[home_row][c] is None for c in (1, 2, 3)
                    ) and not _chess_attacked(board, home_row, 3, enemy) and not _chess_attacked(board, home_row, 2, enemy):
                        moves.append({"from": [row, col], "to": [home_row, 2], "castle": True})

    legal = []
    for move in moves:
        preview = _chess_apply_board(board, move)
        if not _chess_in_check(preview, white):
            legal.append(move)
    return legal


def _chess_move(state: dict, player_id: str, data: dict):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    try:
        fr = data.get("from")
        to = data.get("to")
        if not isinstance(fr, list) or not isinstance(to, list) or len(fr) != 2 or len(to) != 2:
            raise ValueError
        fr = [int(fr[0]), int(fr[1])]
        to = [int(to[0]), int(to[1])]
    except (TypeError, ValueError):
        raise ValueError("Не удалось определить ход.")
    if not all(_inside(*sq) for sq in (fr, to)):
        raise ValueError("Клетка находится за пределами доски.")

    legal = _chess_pseudo_moves(state, player_id)
    move = next((item for item in legal if item["from"] == fr and item["to"] == to), None)
    if move is None:
        raise ValueError("Так ходить нельзя.")

    board = state["board"]
    moving = board[fr[0]][fr[1]]
    captured = board[to[0]][to[1]]
    promotion = str(data.get("promotion", "q")).lower()
    if promotion not in {"q", "r", "b", "n"}:
        promotion = "q"

    rights = set(state.get("castling", []))
    if moving == "K":
        rights.difference_update({"K", "Q"})
    elif moving == "k":
        rights.difference_update({"k", "q"})
    if fr == [7, 0] or (to == [7, 0] and captured == "R"):
        rights.discard("Q")
    if fr == [7, 7] or (to == [7, 7] and captured == "R"):
        rights.discard("K")
    if fr == [0, 0] or (to == [0, 0] and captured == "r"):
        rights.discard("q")
    if fr == [0, 7] or (to == [0, 7] and captured == "r"):
        rights.discard("k")

    new_board = _chess_apply_board(board, move, promotion)
    state["board"] = new_board
    state["castling"] = sorted(rights)
    state["en_passant"] = (
        [(fr[0] + to[0]) // 2, fr[1]]
        if moving.lower() == "p" and abs(to[0] - fr[0]) == 2 else None
    )
    state["halfmove_clock"] = 0 if moving.lower() == "p" or captured or move.get("en_passant") else state.get("halfmove_clock", 0) + 1
    if moving.islower():
        state["fullmove_number"] = state.get("fullmove_number", 1) + 1
    state["last_move"] = {"from": fr, "to": to, "piece": moving, "promotion": promotion if moving.lower() == "p" and to[0] in (0, 7) else None}
    opponent = _other(state["order"], player_id)
    state["turn"] = opponent
    white_to_move = state["color_by_player"][opponent] == "w"
    in_check = _chess_in_check(new_board, white_to_move)
    state["check"] = in_check
    next_moves = _chess_pseudo_moves(state, opponent)
    if not next_moves:
        if in_check:
            return {"winner": player_id, "text": "Мат! Победа в шахматах."}
        return {"draw": True, "text": "Пат! Ничья."}
    return None



_CHESS_AI_VALUES = {"p": 100, "n": 320, "b": 335, "r": 500, "q": 950, "k": 20000}
_CHESS_AI_MATE = 100000
_CHESS_AI_INF = 110000


def _chess_ai_key(state, player_id):
    return (
        tuple(tuple(row) for row in state["board"]),
        player_id,
        tuple(sorted(state.get("castling", []))),
        tuple(state.get("en_passant") or ()),
        min(100, int(state.get("halfmove_clock", 0))),
    )


def _chess_ai_evaluate_white(state):
    board = state["board"]
    score = 0
    bishops = {True: 0, False: 0}
    for row in range(8):
        for col in range(8):
            piece = board[row][col]
            if not piece:
                continue
            white = piece.isupper()
            kind = piece.lower()
            value = _CHESS_AI_VALUES[kind]
            sign = 1 if white else -1
            if kind == "b":
                bishops[white] += 1
            if kind == "p":
                advance = 6 - row if white else row - 1
                value += max(0, advance) * 7
                if col in (3, 4):
                    value += 5
            elif kind in ("n", "b"):
                center = 7 - (abs(2 * row - 7) + abs(2 * col - 7))
                value += center * (5 if kind == "n" else 3)
            elif kind == "q":
                center = 7 - (abs(2 * row - 7) + abs(2 * col - 7))
                value += center
            elif kind == "r":
                advance = 7 - row if white else row
                value += max(0, advance - 1) * 2
            score += sign * value
    if bishops[True] >= 2:
        score += 26
    if bishops[False] >= 2:
        score -= 26
    return score


def _chess_ai_eval_for_turn(state, player_id):
    white_score = _chess_ai_evaluate_white(state)
    return white_score if state["color_by_player"][player_id] == "w" else -white_score


def _chess_ai_child(state, player_id, move):
    board = state["board"]
    fr, to = move["from"], move["to"]
    moving = board[fr[0]][fr[1]]
    captured = board[to[0]][to[1]]
    if move.get("en_passant"):
        captured = "p" if moving.isupper() else "P"
    new_board = [row[:] for row in board]
    fr_row, fr_col = fr
    to_row, to_col = to
    moving_piece = new_board[fr_row][fr_col]
    new_board[fr_row][fr_col] = None
    if move.get("en_passant"):
        new_board[fr_row][to_col] = None
    if move.get("castle"):
        if to_col == 6:
            new_board[to_row][5], new_board[to_row][7] = new_board[to_row][7], None
        else:
            new_board[to_row][3], new_board[to_row][0] = new_board[to_row][0], None
    if moving_piece and moving_piece.lower() == "p" and to_row in (0, 7):
        moving_piece = "Q" if moving_piece.isupper() else "q"
    new_board[to_row][to_col] = moving_piece
    rights = set(state.get("castling", []))
    if moving == "K":
        rights.difference_update({"K", "Q"})
    elif moving == "k":
        rights.difference_update({"k", "q"})
    if fr == [7, 0] or (to == [7, 0] and captured == "R"):
        rights.discard("Q")
    if fr == [7, 7] or (to == [7, 7] and captured == "R"):
        rights.discard("K")
    if fr == [0, 0] or (to == [0, 0] and captured == "r"):
        rights.discard("q")
    if fr == [0, 7] or (to == [0, 7] and captured == "r"):
        rights.discard("k")
    opponent = _other(state["order"], player_id)
    return {
        "phase": "play",
        "order": state["order"],
        "turn": opponent,
        "color_by_player": state["color_by_player"],
        "board": new_board,
        "castling": sorted(rights),
        "en_passant": (
            [(fr[0] + to[0]) // 2, fr[1]]
            if moving.lower() == "p" and abs(to[0] - fr[0]) == 2 else None
        ),
        "halfmove_clock": (
            0 if moving.lower() == "p" or captured or move.get("en_passant")
            else int(state.get("halfmove_clock", 0)) + 1
        ),
        "fullmove_number": int(state.get("fullmove_number", 1)) + (1 if moving.islower() else 0),
    }


def _chess_ai_move_score(state, move):
    board = state["board"]
    fr, to = move["from"], move["to"]
    attacker = board[fr[0]][fr[1]]
    victim = board[to[0]][to[1]]
    if move.get("en_passant"):
        victim = "p" if attacker.isupper() else "P"
    score = 0
    if victim:
        score += 10000 + 10 * _CHESS_AI_VALUES[victim.lower()] - _CHESS_AI_VALUES[attacker.lower()]
    if attacker.lower() == "p" and to[0] in (0, 7):
        score += 9000
    if move.get("castle"):
        score += 80
    return score


def _chess_ai_order_moves(state, player_id, moves, preferred=None):
    preferred_key = (
        (tuple(preferred["from"]), tuple(preferred["to"])) if preferred else None
    )
    return sorted(
        moves,
        key=lambda move: (
            (tuple(move["from"]), tuple(move["to"])) == preferred_key,
            _chess_ai_move_score(state, move),
        ),
        reverse=True,
    )


def _chess_ai_quiescence(state, player_id, alpha, beta, ply, remaining, context):
    context["nodes"] += 1
    if context["nodes"] >= context["max_nodes"]:
        context["aborted"] = True
        return _chess_ai_eval_for_turn(state, player_id)
    if int(state.get("halfmove_clock", 0)) >= 100:
        return 0

    white_to_move = state["color_by_player"][player_id] == "w"
    in_check = _chess_in_check(state["board"], white_to_move)
    stand_pat = _chess_ai_eval_for_turn(state, player_id)
    if in_check and remaining < 0:
        return stand_pat - 350
    if not in_check:
        if stand_pat >= beta:
            return beta
        alpha = max(alpha, stand_pat)
        if remaining <= 0:
            return stand_pat

    moves = _chess_pseudo_moves(state, player_id)
    if not moves:
        return -_CHESS_AI_MATE + ply if in_check else 0
    if not in_check:
        moves = [
            move for move in moves
            if state["board"][move["to"][0]][move["to"][1]] is not None
            or move.get("en_passant")
            or (
                state["board"][move["from"][0]][move["from"][1]].lower() == "p"
                and move["to"][0] in (0, 7)
            )
        ]
        if not moves:
            return stand_pat

    best = -_CHESS_AI_INF if in_check else stand_pat
    for move in _chess_ai_order_moves(state, player_id, moves):
        opponent = _other(state["order"], player_id)
        child = _chess_ai_child(state, player_id, move)
        value = -_chess_ai_quiescence(
            child, opponent, -beta, -alpha, ply + 1, remaining - 1, context
        )
        if context["aborted"]:
            return best if best > -_CHESS_AI_INF else stand_pat
        best = max(best, value)
        alpha = max(alpha, value)
        if alpha >= beta:
            break
    return best


def _chess_ai_negamax(state, player_id, depth, alpha, beta, ply, context):
    context["nodes"] += 1
    if context["nodes"] >= context["max_nodes"]:
        context["aborted"] = True
        return _chess_ai_eval_for_turn(state, player_id)
    if int(state.get("halfmove_clock", 0)) >= 100:
        return 0

    white_to_move = state["color_by_player"][player_id] == "w"
    moves = _chess_pseudo_moves(state, player_id)
    in_check = _chess_in_check(state["board"], white_to_move)
    if not moves:
        return -_CHESS_AI_MATE + ply if in_check else 0
    if depth <= 0:
        return _chess_ai_quiescence(
            state, player_id, alpha, beta, ply, 0, context
        )

    key = _chess_ai_key(state, player_id)
    preferred = context["table"].get(key)
    moves = _chess_ai_order_moves(state, player_id, moves, preferred)
    best = -_CHESS_AI_INF
    best_move = None
    for move in moves:
        opponent = _other(state["order"], player_id)
        child = _chess_ai_child(state, player_id, move)
        value = -_chess_ai_negamax(
            child, opponent, depth - 1, -beta, -alpha, ply + 1, context
        )
        if context["aborted"]:
            return best if best > -_CHESS_AI_INF else _chess_ai_eval_for_turn(state, player_id)
        if value > best:
            best = value
            best_move = move
        alpha = max(alpha, value)
        if alpha >= beta:
            break
    if best_move is not None:
        context["table"][key] = best_move
    return best


def choose_chess_move(state: dict, player_id: str):
    """Choose tactically safe moves with a persistent, varied playing style."""
    if state.get("turn") != player_id:
        return None

    opponent = _other(state["order"], player_id)
    moving_white = state["color_by_player"][player_id] == "w"
    opponent_white = not moving_white
    rng = secrets.SystemRandom()
    style = state.get("_ai_style") or rng.choice(
        ("development", "central", "aggressive", "flank", "solid")
    )

    def legal_moves(position, side_id):
        side_white = position["color_by_player"][side_id] == "w"
        result = []
        for candidate in _chess_pseudo_moves(position, side_id):
            preview = _chess_ai_child(position, side_id, candidate)
            if not _chess_in_check(preview["board"], side_white):
                result.append(candidate)
        return result

    def hanging_penalty(board, side_white):
        penalty = 0
        for row in range(8):
            for col in range(8):
                piece = board[row][col]
                if not piece or _chess_white(piece) != side_white or piece.lower() == "k":
                    continue
                if (
                    _chess_attacked(board, row, col, not side_white)
                    and not _chess_attacked(board, row, col, side_white)
                ):
                    penalty += int(_CHESS_AI_VALUES[piece.lower()] * 0.32)
        return penalty

    def style_bonus(position, move):
        board = position["board"]
        fr, to = move["from"], move["to"]
        piece = board[fr[0]][fr[1]]
        if not piece:
            return 0
        kind = piece.lower()
        home_row = 7 if moving_white else 0
        target_row, target_col = to
        center_distance = abs(target_col - 3.5) + abs(target_row - 3.5)
        bonus = 0

        # Give each match personality a recognizable first response to 1.e4.
        # All listed moves are legal from the normal starting position.
        if not moving_white and int(position.get("fullmove_number", 1)) == 1:
            opening_moves = {
                "development": ((0, 6), (2, 5)),  # Nf6
                "central": ((1, 3), (3, 3)),      # d5
                "aggressive": ((1, 2), (3, 2)),   # c5
                "flank": ((1, 6), (2, 6)),        # g6
                "solid": ((1, 4), (2, 4)),        # e6
            }
            if (tuple(fr), tuple(to)) == opening_moves.get(style):
                bonus += 360

        if style == "development":
            if kind in {"n", "b"} and fr[0] == home_row and target_row != home_row:
                bonus += 82
            if move.get("castle"):
                bonus += 90
            if kind == "q" and fr[0] == home_row and target_row != home_row:
                bonus -= 45
        elif style == "central":
            if kind == "p" and target_col in (3, 4):
                bonus += 68 if target_row in (3, 4) else 32
            elif kind in {"n", "b"}:
                bonus += max(0, int((5.5 - center_distance) * 18))
        elif style == "aggressive":
            victim = board[target_row][target_col]
            if victim or move.get("en_passant"):
                bonus += 55
            if kind in {"n", "b", "q", "r"} and center_distance < 3.5:
                bonus += 32
            enemy_king = "k" if moving_white else "K"
            king_pos = next(
                ((r, c) for r in range(8) for c in range(8) if board[r][c] == enemy_king),
                None,
            )
            if king_pos and max(abs(target_row - king_pos[0]), abs(target_col - king_pos[1])) <= 2:
                bonus += 38
        elif style == "flank":
            if kind == "p" and target_col in (0, 1, 6, 7):
                bonus += 66
            elif kind in {"n", "b"} and target_col in (1, 2, 5, 6):
                bonus += 24
        elif style == "solid":
            if move.get("castle"):
                bonus += 105
            if kind == "p" and target_col in (2, 3, 4, 5):
                bonus += 38
            if kind == "k" and target_row == fr[0] and target_col == fr[1]:
                bonus -= 100
        return bonus

    moves = legal_moves(state, player_id)
    if not moves:
        return None

    rng.shuffle(moves)
    quick = []
    for move in moves:
        child = _chess_ai_child(state, player_id, move)
        score = _chess_ai_eval_for_turn(child, player_id)
        if _chess_in_check(child["board"], opponent_white):
            score += 24
        quick.append((score, move, child))

    quick.sort(key=lambda item: item[0], reverse=True)
    # A wider candidate set lets different styles choose genuinely different plans.
    candidates = quick[:18]
    if not moving_white and int(state.get("fullmove_number", 1)) == 1:
        opening_moves = {
            "development": ((0, 6), (2, 5)),
            "central": ((1, 3), (3, 3)),
            "aggressive": ((1, 2), (3, 2)),
            "flank": ((1, 6), (2, 6)),
            "solid": ((1, 4), (2, 4)),
        }
        preferred = opening_moves.get(style)
        preferred_item = next(
            (
                item for item in quick
                if (tuple(item[1]["from"]), tuple(item[1]["to"])) == preferred
            ),
            None,
        )
        if preferred_item is not None and preferred_item not in candidates:
            candidates.append(preferred_item)
    evaluated = []

    for static_score, move, child in candidates:
        replies = legal_moves(child, opponent)
        if not replies:
            score = (
                _CHESS_AI_MATE - 1
                if _chess_in_check(child["board"], opponent_white)
                else 0
            )
            evaluated.append((score + style_bonus(state, move), move))
            continue

        worst_reply = _CHESS_AI_INF
        for reply in replies:
            after_reply = _chess_ai_child(child, opponent, reply)
            score = _chess_ai_eval_for_turn(after_reply, player_id)
            score -= hanging_penalty(after_reply["board"], moving_white)
            if _chess_in_check(after_reply["board"], moving_white):
                score -= 65
            if score < worst_reply:
                worst_reply = score

        final_score = int(worst_reply * 0.88 + static_score * 0.12)
        final_score += style_bonus(state, move)
        # Randomness now affects candidate selection, not just a tiny tie-break.
        final_score += rng.randint(-28, 28)
        evaluated.append((final_score, move))

    if not evaluated:
        chosen = rng.choice(moves)
        return {"from": list(chosen["from"]), "to": list(chosen["to"])}

    evaluated.sort(key=lambda item: item[0], reverse=True)
    best_score = evaluated[0][0]
    pool = [
        (score, move) for score, move in evaluated
        if score >= best_score - 340
    ][:10]
    if len(pool) < 4:
        pool = evaluated[:min(7, len(evaluated))]

    # Exponential weighting favours good moves while allowing different plans
    # when several choices are close enough in quality.
    weights = [
        2 ** (max(-700, score - best_score) / 180)
        for score, _ in pool
    ]
    chosen = rng.choices([move for _, move in pool], weights=weights, k=1)[0]
    return {"from": list(chosen["from"]), "to": list(chosen["to"])}


# Checkers

def _checkers_capture_moves(state: dict, player_id: str, only_piece=None) -> list[dict]:
    board = state["board"]
    side = state["side_by_player"][player_id]
    enemy = "b" if side == "w" else "w"
    out = []
    for row in range(8):
        for col in range(8):
            piece = board[row][col]
            if not piece or piece.lower() != side:
                continue
            if only_piece and [row, col] != only_piece:
                continue
            directions = ((-1, -1), (-1, 1), (1, -1), (1, 1)) if piece.isupper() else (
                ((-1, -1), (-1, 1)) if side == "w" else ((1, -1), (1, 1))
            )
            for dr, dc in directions:
                mr, mc = row + dr, col + dc
                tr, tc = row + 2 * dr, col + 2 * dc
                if _inside(tr, tc) and board[mr][mc] and board[mr][mc].lower() == enemy and board[tr][tc] is None:
                    out.append({"from": [row, col], "to": [tr, tc], "capture": [mr, mc]})
    return out


def _checkers_legal_moves(state: dict, player_id: str) -> list[dict]:
    if state.get("turn") != player_id:
        return []
    forced = state.get("forced_piece")
    captures = _checkers_capture_moves(state, player_id, forced)
    if captures:
        return captures
    if forced:
        return []
    board = state["board"]
    side = state["side_by_player"][player_id]
    moves = []
    for row in range(8):
        for col in range(8):
            piece = board[row][col]
            if not piece or piece.lower() != side:
                continue
            directions = ((-1, -1), (-1, 1), (1, -1), (1, 1)) if piece.isupper() else (
                ((-1, -1), (-1, 1)) if side == "w" else ((1, -1), (1, 1))
            )
            for dr, dc in directions:
                tr, tc = row + dr, col + dc
                if _inside(tr, tc) and board[tr][tc] is None:
                    moves.append({"from": [row, col], "to": [tr, tc], "capture": None})
    return moves


def _checkers_move(state: dict, player_id: str, data: dict):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    try:
        fr = [int(data["from"][0]), int(data["from"][1])]
        to = [int(data["to"][0]), int(data["to"][1])]
    except (KeyError, TypeError, ValueError, IndexError):
        raise ValueError("Не удалось определить ход.")
    if not all(_inside(*sq) for sq in (fr, to)):
        raise ValueError("Клетка находится за пределами доски.")
    move = next((m for m in _checkers_legal_moves(state, player_id)
                 if m["from"] == fr and m["to"] == to), None)
    if move is None:
        raise ValueError("Этот ход недоступен. Возможно, нужно бить другой шашкой.")
    board = state["board"]
    piece = board[fr[0]][fr[1]]
    board[fr[0]][fr[1]] = None
    board[to[0]][to[1]] = piece
    if move["capture"]:
        cr, cc = move["capture"]
        board[cr][cc] = None
    crowned = (piece == "w" and to[0] == 0) or (piece == "b" and to[0] == 7)
    if crowned:
        board[to[0]][to[1]] = piece.upper()
    state["last_move"] = {"from": fr, "to": to, "capture": move["capture"], "crowned": crowned}

    if move["capture"] and not crowned:
        follow = _checkers_capture_moves(state, player_id, to)
        if follow:
            state["forced_piece"] = to
            return None

    state["forced_piece"] = None
    opponent = _other(state["order"], player_id)
    state["turn"] = opponent
    if not _checkers_legal_moves(state, opponent):
        return {"winner": player_id, "text": "У соперника не осталось ходов. Победа!"}
    return None


# Dominoes

def _domino_can_play(tile: list[int], left_end, right_end, opening_tile=None) -> bool:
    if left_end is None:
        return tile == opening_tile
    return tile[0] in (left_end, right_end) or tile[1] in (left_end, right_end)


def _domino_any_play(state: dict, player_id: str) -> bool:
    return any(_domino_can_play(tile, state["left_end"], state["right_end"], state["opening_tile"])
               for tile in state["hands"].get(player_id, []))


def _domino_ends(state: dict) -> tuple[int | None, int | None]:
    if not state["board"]:
        return None, None
    return state["board"][0][0], state["board"][-1][1]


def _domino_play(state: dict, player_id: str, data: dict):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    hand = state["hands"].get(player_id, [])
    try:
        index = int(data.get("index"))
    except (TypeError, ValueError):
        raise ValueError("Не удалось выбрать костяшку.")
    if not 0 <= index < len(hand):
        raise ValueError("Этой костяшки нет в руке.")
    tile = list(hand[index])
    left, right = _domino_ends(state)
    side = str(data.get("side", "right"))
    if not state["board"]:
        if tile != state["opening_tile"]:
            raise ValueError("Первым нужно выложить самую старшую дубль-костяшку.")
        side = "right"
        placed = tile
    elif side == "left":
        if tile[1] == left:
            placed = tile
        elif tile[0] == left:
            placed = [tile[1], tile[0]]
        else:
            raise ValueError("Костяшка не подходит к левому краю.")
        state["board"].insert(0, placed)
    elif side == "right":
        if tile[0] == right:
            placed = tile
        elif tile[1] == right:
            placed = [tile[1], tile[0]]
        else:
            raise ValueError("Костяшка не подходит к правому краю.")
        state["board"].append(placed)
    else:
        raise ValueError("Выбери левый или правый край.")
    if not state["board"]:
        state["board"].append(placed)
    hand.pop(index)
    state["left_end"], state["right_end"] = _domino_ends(state)
    state["passes"] = 0
    state["last_move"] = {"player": player_id, "tile": placed, "side": side}
    state["turn"] = _other(state["order"], player_id)
    if not hand:
        return {"winner": player_id, "text": "Все костяшки выложены. Победа в домино!"}
    return None


def _domino_draw(state: dict, player_id: str):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    if _domino_any_play(state, player_id):
        raise ValueError("У тебя уже есть подходящая костяшка. Сначала сделай ход.")
    pile = state.get("draw_pile", [])
    if not pile:
        raise ValueError("Базар пуст. Нажми «Пас».")
    state["hands"][player_id].append(pile.pop())
    state["last_move"] = {"player": player_id, "draw": True}
    return None


def _domino_pass(state: dict, player_id: str):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    if state.get("draw_pile"):
        raise ValueError("В базаре ещё есть костяшки. Сначала добери одну.")
    if _domino_any_play(state, player_id):
        raise ValueError("Есть подходящая костяшка. Сделай ход.")
    state["passes"] = state.get("passes", 0) + 1
    state["last_move"] = {"player": player_id, "pass": True}
    if state["passes"] >= len(state["order"]):
        pips = {pid: sum(a + b for a, b in hand) for pid, hand in state["hands"].items()}
        best = min(pips.values())
        winners = [pid for pid, score in pips.items() if score == best]
        if len(winners) == 1:
            return {"winner": winners[0], "text": f"Игра заблокирована. Победитель — игрок с наименьшей суммой очков ({best})."}
        return {"draw": True, "text": "Игра заблокирована. Ничья по очкам."}
    state["turn"] = _other(state["order"], player_id)
    return None


# Dots and Boxes

def _dots_key(orientation: str, row: int, col: int) -> str:
    return f"{orientation}:{row}:{col}"


def _dots_box_edges(row: int, col: int) -> tuple[str, str, str, str]:
    return (
        _dots_key("h", row, col),
        _dots_key("h", row + 1, col),
        _dots_key("v", row, col),
        _dots_key("v", row, col + 1),
    )


def _dots_line(state: dict, player_id: str, data: dict):
    if state.get("turn") != player_id:
        raise ValueError("Сейчас ход другого игрока.")
    orientation = str(data.get("orientation", ""))
    try:
        row, col = int(data.get("row")), int(data.get("col"))
    except (TypeError, ValueError):
        raise ValueError("Не удалось определить линию.")
    rows, cols = state["rows"], state["cols"]
    if orientation == "h":
        valid = 0 <= row <= rows and 0 <= col < cols
    elif orientation == "v":
        valid = 0 <= row < rows and 0 <= col <= cols
    else:
        valid = False
    if not valid:
        raise ValueError("Этой линии нет на поле.")
    key = _dots_key(orientation, row, col)
    if key in state["lines"]:
        raise ValueError("Эта линия уже нарисована.")
    state["lines"].append(key)
    state["last_line"] = {"orientation": orientation, "row": row, "col": col, "player": player_id}
    claimed = []
    candidates = []
    if orientation == "h":
        if row > 0:
            candidates.append((row - 1, col))
        if row < rows:
            candidates.append((row, col))
    else:
        if col > 0:
            candidates.append((row, col - 1))
        if col < cols:
            candidates.append((row, col))
    for br, bc in candidates:
        box_key = f"{br}:{bc}"
        if box_key not in state["boxes"] and all(edge in state["lines"] for edge in _dots_box_edges(br, bc)):
            state["boxes"][box_key] = player_id
            state["scores"][player_id] = state["scores"].get(player_id, 0) + 1
            claimed.append(box_key)

    total_edges = rows * (cols + 1) + (rows + 1) * cols
    if len(state["lines"]) >= total_edges:
        best = max(state["scores"].values())
        winners = [pid for pid, score in state["scores"].items() if score == best]
        if len(winners) == 1:
            return {"winner": winners[0], "text": f"Все квадраты заняты. Победа: {state['scores'][winners[0]]} квадрата!"}
        return {"draw": True, "text": "Все квадраты заняты. Ничья!"}
    if not claimed:
        state["turn"] = _other(state["order"], player_id)
    return None


def handle_action(game: str, state: dict, player_id: str, action: str, data: dict):
    if game == "chess" and action == "chess_move":
        return _chess_move(state, player_id, data)
    if game == "checkers" and action == "checkers_move":
        return _checkers_move(state, player_id, data)
    if game == "dominoes":
        if action == "domino_play":
            return _domino_play(state, player_id, data)
        if action == "domino_draw":
            return _domino_draw(state, player_id)
        if action == "domino_pass":
            return _domino_pass(state, player_id)
    if game == "dots" and action == "dots_line":
        return _dots_line(state, player_id, data)
    raise ValueError("Неизвестное действие для этой игры.")


def safe_state(game: str, raw_state: dict, player_id: str) -> dict:
    state = copy.deepcopy(raw_state)
    if game == "chess":
        state["legal_moves"] = _chess_pseudo_moves(state, player_id) if state.get("turn") == player_id else []
    elif game == "checkers":
        state["legal_moves"] = _checkers_legal_moves(state, player_id)
    elif game == "dominoes":
        hands = state.pop("hands", {})
        state["my_hand"] = copy.deepcopy(hands.get(player_id, []))
        state["hand_counts"] = {pid: len(hand) for pid, hand in hands.items()}
        state["draw_count"] = len(state.get("draw_pile", []))
        state["my_opening_tile"] = (
            list(state.get("opening_tile", []))
            if state.get("turn") == player_id and not state.get("board") else None
        )
        state.pop("draw_pile", None)
        state.pop("opening_tile", None)
    return state
