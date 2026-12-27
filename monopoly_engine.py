"""Original property-trading board game engine for UGRAX Games."""
from __future__ import annotations

import secrets

GROUP_COLORS = {
    "brown": "#9b6845", "cyan": "#72c9d6", "pink": "#d985b8", "orange": "#ed9a4c",
    "red": "#df6262", "yellow": "#e6c45b", "green": "#63a981", "blue": "#718fd6",
}
SPACES = [
    {"kind":"start","name":"СТАРТ","short":"СТАРТ","hint":"Получай 200 при прохождении."},
    {"kind":"property","name":"Тихая набережная","short":"Набережная","group":"brown","price":60,"rents":[2,10,30,90,160,250],"house_cost":50},
    {"kind":"card","name":"Городской фонд","short":"Фонд","deck":"fund"},
    {"kind":"property","name":"Старый переулок","short":"Переулок","group":"brown","price":60,"rents":[4,20,60,180,320,450],"house_cost":50},
    {"kind":"tax","name":"Муниципальный сбор","short":"Сбор","amount":200},
    {"kind":"station","name":"Северный вокзал","short":"Сев. вокзал","price":200,"rents":[25,50,100,200]},
    {"kind":"property","name":"Берёзовый бульвар","short":"Берёзовый","group":"cyan","price":100,"rents":[6,30,90,270,400,550],"house_cost":50},
    {"kind":"card","name":"Событие","short":"Событие","deck":"event"},
    {"kind":"property","name":"Озёрный проезд","short":"Озёрный","group":"cyan","price":100,"rents":[6,30,90,270,400,550],"house_cost":50},
    {"kind":"property","name":"Сосновая улица","short":"Сосновая","group":"cyan","price":120,"rents":[8,40,100,300,450,600],"house_cost":50},
    {"kind":"jail","name":"Просто в гостях","short":"Гости"},
    {"kind":"property","name":"Театральная площадь","short":"Театральная","group":"pink","price":140,"rents":[10,50,150,450,625,750],"house_cost":100},
    {"kind":"utility","name":"Электростанция","short":"Электро","price":150},
    {"kind":"property","name":"Музейный квартал","short":"Музейный","group":"pink","price":140,"rents":[10,50,150,450,625,750],"house_cost":100},
    {"kind":"property","name":"Садовая улица","short":"Садовая","group":"pink","price":160,"rents":[12,60,180,500,700,900],"house_cost":100},
    {"kind":"station","name":"Речной вокзал","short":"Реч. вокзал","price":200,"rents":[25,50,100,200]},
    {"kind":"property","name":"Мастерская улица","short":"Мастерская","group":"orange","price":180,"rents":[14,70,200,550,750,950],"house_cost":100},
    {"kind":"card","name":"Городской фонд","short":"Фонд","deck":"fund"},
    {"kind":"property","name":"Фабричный проспект","short":"Фабричный","group":"orange","price":180,"rents":[14,70,200,550,750,950],"house_cost":100},
    {"kind":"property","name":"Кленовый проспект","short":"Кленовый","group":"orange","price":200,"rents":[16,80,220,600,800,1000],"house_cost":100},
    {"kind":"parking","name":"Свободная стоянка","short":"Стоянка"},
    {"kind":"property","name":"Рубиновая улица","short":"Рубиновая","group":"red","price":220,"rents":[18,90,250,700,875,1050],"house_cost":150},
    {"kind":"card","name":"Событие","short":"Событие","deck":"event"},
    {"kind":"property","name":"Площадь Маяка","short":"Маяк","group":"red","price":220,"rents":[18,90,250,700,875,1050],"house_cost":150},
    {"kind":"property","name":"Солнечный проспект","short":"Солнечный","group":"red","price":240,"rents":[20,100,300,750,925,1100],"house_cost":150},
    {"kind":"station","name":"Западный вокзал","short":"Зап. вокзал","price":200,"rents":[25,50,100,200]},
    {"kind":"property","name":"Янтарная улица","short":"Янтарная","group":"yellow","price":260,"rents":[22,110,330,800,975,1150],"house_cost":150},
    {"kind":"property","name":"Парк Фонарей","short":"Парк","group":"yellow","price":260,"rents":[22,110,330,800,975,1150],"house_cost":150},
    {"kind":"utility","name":"Водоканал","short":"Вода","price":150},
    {"kind":"property","name":"Золотой бульвар","short":"Золотой","group":"yellow","price":280,"rents":[24,120,360,850,1025,1200],"house_cost":150},
    {"kind":"go_jail","name":"Отправляйся в изолятор","short":"В изолятор"},
    {"kind":"property","name":"Лазурная площадь","short":"Лазурная","group":"green","price":300,"rents":[26,130,390,900,1100,1275],"house_cost":200},
    {"kind":"property","name":"Высотный проспект","short":"Высотный","group":"green","price":300,"rents":[26,130,390,900,1100,1275],"house_cost":200},
    {"kind":"card","name":"Городской фонд","short":"Фонд","deck":"fund"},
    {"kind":"property","name":"Площадь Меридиана","short":"Меридиан","group":"green","price":320,"rents":[28,150,450,1000,1200,1400],"house_cost":200},
    {"kind":"station","name":"Южный вокзал","short":"Юж. вокзал","price":200,"rents":[25,50,100,200]},
    {"kind":"card","name":"Событие","short":"Событие","deck":"event"},
    {"kind":"property","name":"Облачная набережная","short":"Облачная","group":"blue","price":350,"rents":[35,175,500,1100,1300,1500],"house_cost":200},
    {"kind":"tax","name":"Городской налог","short":"Налог","amount":100},
    {"kind":"property","name":"Башенная площадь","short":"Башенная","group":"blue","price":400,"rents":[50,200,600,1400,1700,2000],"house_cost":200},
]
FUND_CARDS = [
    {"text":"Город вернул часть переплаты. Получи 100.","kind":"cash","amount":100},
    {"text":"Премия за полезную инициативу. Получи 150.","kind":"cash","amount":150},
    {"text":"Оплати ремонт общего имущества: 80.","kind":"cash","amount":-80},
    {"text":"Возврат залога. Получи 50.","kind":"cash","amount":50},
    {"text":"Оплати городской сервис: 50.","kind":"cash","amount":-50},
    {"text":"Перейди на Старт и получи 200.","kind":"move","position":0},
    {"text":"Тебя пригласили на общественное мероприятие. Получи 25.","kind":"cash","amount":25},
    {"text":"Пропусти ход в городском изоляторе.","kind":"jail"},
    {"text":"Нашёл старый конверт с накоплениями. Получи 100.","kind":"cash","amount":100},
    {"text":"Оплати обслуживание недвижимости: 40 за дом и 115 за отель.","kind":"repair","house":40,"hotel":115},
]
EVENT_CARDS = [
    {"text":"Срочная поездка на Старт. Получи 200.","kind":"move","position":0},
    {"text":"Продвинься к Театральной площади.","kind":"move","position":11},
    {"text":"Перейди на Северный вокзал.","kind":"move","position":5},
    {"text":"Вернись на три клетки назад.","kind":"back","steps":3},
    {"text":"Оплати городской штраф: 75.","kind":"cash","amount":-75},
    {"text":"Получен грант на развитие. Получи 120.","kind":"cash","amount":120},
    {"text":"Отправляйся в изолятор. Старт не оплачивается.","kind":"jail"},
    {"text":"Продвинься на Площадь Маяка.","kind":"move","position":23},
    {"text":"Получена компенсация. Получи 50.","kind":"cash","amount":50},
    {"text":"Переходи на Северный вокзал.","kind":"move","position":5},
]

def _shuffle(values):
    result = list(values)
    secrets.SystemRandom().shuffle(result)
    return result

def create_state(players):
    player_ids = [p["id"] for p in players]
    order = _shuffle(player_ids)
    return {
        "phase": "turn", "order": order, "turn": order[0],
        "accounts": {pid: {"cash": 1500, "position": 0, "jail_turns": 0, "bankrupt": False} for pid in order},
        "properties": {str(i): {"owner": None, "houses": 0, "mortgaged": False} for i, s in enumerate(SPACES) if s["kind"] in {"property", "station", "utility"}},
        "spaces": SPACES, "dice": [0, 0], "rolled": False, "can_end_turn": False,
        "extra_roll": False, "doubles_count": 0, "pending": None, "auction": None,
        "fund_deck": _shuffle(FUND_CARDS), "event_deck": _shuffle(EVENT_CARDS),
        "last_message": "Порядок хода выбран случайно. Бросай кубики!",
        "last_card": "", "trade_offer": None,
    }

def _active(state):
    return [pid for pid in state["order"] if pid in state["accounts"] and not state["accounts"][pid]["bankrupt"]]

def _current(state, pid):
    return state.get("turn") == pid and pid in _active(state)

def _next_turn(state, message="Ход передан следующему игроку."):
    active = _active(state)
    if not active:
        return
    try:
        index = state["order"].index(state.get("turn"))
    except ValueError:
        index = -1
    for step in range(1, len(state["order"]) + 1):
        candidate = state["order"][(index + step) % len(state["order"])]
        if candidate in active:
            state["turn"] = candidate
            break
    state["dice"] = [0, 0]
    state["rolled"] = False
    state["can_end_turn"] = False
    state["extra_roll"] = False
    state["doubles_count"] = 0
    state["pending"] = None
    state["last_message"] = message

def _group_indexes(space_index):
    group = SPACES[space_index].get("group")
    return [i for i, item in enumerate(SPACES) if item.get("group") == group] if group else []

def _owns_group(state, pid, space_index):
    indexes = _group_indexes(space_index)
    return bool(indexes) and all(state["properties"][str(i)]["owner"] == pid for i in indexes)

def _rent(state, space_index, dice_total):
    space = SPACES[space_index]
    prop = state["properties"][str(space_index)]
    owner = prop["owner"]
    if prop["mortgaged"]:
        return 0
    if space["kind"] == "property":
        rent_index = min(5, int(prop["houses"]))
        rent = space["rents"][rent_index]
        if rent_index == 0 and _owns_group(state, owner, space_index):
            rent *= 2
        return rent
    if space["kind"] == "station":
        count = sum(1 for i, item in state["properties"].items() if item["owner"] == owner and SPACES[int(i)]["kind"] == "station")
        return space["rents"][min(3, max(0, count - 1))]
    if space["kind"] == "utility":
        count = sum(1 for i, item in state["properties"].items() if item["owner"] == owner and SPACES[int(i)]["kind"] == "utility")
        return dice_total * (10 if count >= 2 else 4)
    return 0

def _finish_action(state):
    state["pending"] = None
    state["can_end_turn"] = not state.get("extra_roll", False)
    if state.get("extra_roll"):
        state["last_message"] += " Дубль — бросай ещё раз!"
    else:
        state["last_message"] += " Нажми «Завершить ход»."

def _charge(state, payer, amount, payee=None, reason="Платёж"):
    account = state["accounts"][payer]
    amount = max(0, int(amount))
    if account["cash"] >= amount:
        account["cash"] -= amount
        if payee in state["accounts"] and not state["accounts"][payee]["bankrupt"]:
            state["accounts"][payee]["cash"] += amount
        state["last_message"] = f"{reason}: оплачено {amount}."
        return True
    state["pending"] = {"type":"debt","payer":payer,"payee":payee,"amount":amount,"reason":reason}
    state["can_end_turn"] = False
    state["last_message"] = f"Не хватает средств: нужно {amount}, есть {account['cash']}. Используй залог или объяви банкротство."
    return False

def _complete_debt_if_paid(state):
    debt = state.get("pending")
    if not debt or debt.get("type") != "debt":
        return
    account = state["accounts"][debt["payer"]]
    if account["cash"] < debt["amount"]:
        return
    account["cash"] -= debt["amount"]
    payee = debt.get("payee")
    if payee in state["accounts"] and not state["accounts"][payee]["bankrupt"]:
        state["accounts"][payee]["cash"] += debt["amount"]
    state["pending"] = None
    state["can_end_turn"] = not state.get("extra_roll", False)
    state["last_message"] = f"Долг погашен: {debt['amount']}. " + ("Можешь бросить ещё раз." if state.get("extra_roll") else "Заверши ход.")

def _send_to_jail(state, pid, message):
    account = state["accounts"][pid]
    account["position"] = 10
    account["jail_turns"] = 3
    state["dice"] = [0, 0]
    state["rolled"] = False
    state["extra_roll"] = False
    state["can_end_turn"] = False
    state["doubles_count"] = 0
    state["pending"] = None
    _next_turn(state, message)

def _bankrupt(state, pid, creditor=None):
    account = state["accounts"][pid]
    account["bankrupt"] = True
    account["cash"] = 0
    for prop in state["properties"].values():
        if prop["owner"] == pid:
            prop["owner"] = creditor if creditor in state["accounts"] and not state["accounts"][creditor]["bankrupt"] else None
            if prop["owner"] is None:
                prop["houses"] = 0
                prop["mortgaged"] = False
    state["pending"] = None
    state["auction"] = None
    offer = state.get("trade_offer")
    if offer and pid in {offer.get("from"), offer.get("to")}:
        state["trade_offer"] = None
    active = _active(state)
    if len(active) <= 1:
        winner = active[0] if active else None
        return {"result":{"winner":winner,"text":"Партия завершена. Победил последний оставшийся участник."}}
    if state.get("turn") == pid:
        _next_turn(state,"Игрок выбыл из-за банкротства. Ход переходит дальше.")
    else:
        state["last_message"] = "Игрок выбыл из-за банкротства."
    return None

def _draw_card(state, deck_key):
    key = deck_key + "_deck"
    deck = state.get(key, [])
    if not deck:
        deck = _shuffle(FUND_CARDS if deck_key == "fund" else EVENT_CARDS)
    card = deck.pop(0)
    state[key] = deck
    state["last_card"] = card["text"]
    return card

def _resolve_landing(state, pid, dice_total, depth=0):
    if depth > 3 or state["accounts"][pid]["bankrupt"]:
        return
    account = state["accounts"][pid]
    index = account["position"]
    space = SPACES[index]
    kind = space["kind"]
    if kind in {"property","station","utility"}:
        prop = state["properties"][str(index)]
        if prop["owner"] is None:
            state["pending"] = {"type":"buy","player":pid,"space":index,"price":space["price"]}
            state["last_message"] = f"Свободный участок «{space['name']}». Купить за {space['price']}?"
            return
        if prop["owner"] == pid or prop["mortgaged"]:
            state["last_message"] = "Ты на своей территории — платить не нужно."
            return
        rent = _rent(state,index,dice_total)
        _charge(state,pid,rent,prop["owner"],"Аренда за «"+space["name"]+"»")
        return
    if kind == "tax":
        _charge(state,pid,space["amount"],None,space["name"])
        return
    if kind == "card":
        card = _draw_card(state,space["deck"])
        state["last_message"] = card["text"]
        effect = card["kind"]
        if effect == "cash":
            amount = int(card["amount"])
            if amount >= 0:
                account["cash"] += amount
            else:
                _charge(state,pid,-amount,None,"Платёж по карточке")
        elif effect == "move":
            target = int(card["position"])
            old = account["position"]
            if target < old:
                account["cash"] += 200
                state["last_message"] += " Получено 200 за прохождение Старта."
            account["position"] = target
            _resolve_landing(state,pid,dice_total,depth+1)
        elif effect == "back":
            account["position"] = (account["position"] - int(card["steps"])) % 40
            _resolve_landing(state,pid,dice_total,depth+1)
        elif effect == "jail":
            _send_to_jail(state,pid,"Карточка отправляет тебя в изолятор.")
        elif effect == "repair":
            houses = sum(p["houses"] for p in state["properties"].values() if p["owner"] == pid and p["houses"] < 5)
            hotels = sum(1 for p in state["properties"].values() if p["owner"] == pid and p["houses"] == 5)
            total = houses*int(card["house"])+hotels*int(card["hotel"])
            if total:
                _charge(state,pid,total,None,"Обслуживание недвижимости")
        return
    if kind == "go_jail":
        _send_to_jail(state,pid,"Ты отправлен в изолятор. Старт не оплачивается.")
        return
    if kind == "start":
        state["last_message"] = "Ты остановился на Старте."
    elif kind == "parking":
        state["last_message"] = "Свободная стоянка. Отдохни до следующего хода."
    elif kind == "jail":
        state["last_message"] = "Ты просто в гостях. Продолжай игру."

def _move_player(state, pid, total):
    account = state["accounts"][pid]
    old = account["position"]
    new = (old + total) % 40
    if old + total >= 40:
        account["cash"] += 200
        state["last_message"] = "Ты прошёл Старт и получил 200."
    account["position"] = new
    _resolve_landing(state,pid,total)

def _settle_auction(state):
    auction = state.get("auction")
    if not auction:
        return
    space_index = auction["space"]
    bidder = auction.get("high_bidder")
    if bidder and not state["accounts"][bidder]["bankrupt"]:
        price = int(auction["high_bid"])
        if state["accounts"][bidder]["cash"] >= price:
            state["accounts"][bidder]["cash"] -= price
            state["properties"][str(space_index)]["owner"] = bidder
            state["last_message"] = f"«{SPACES[space_index]['name']}» куплена на торгах за {price}."
        else:
            state["last_message"] = "Торги завершены: победителю не хватило средств."
    else:
        state["last_message"] = "Торги завершены без покупателя."
    state["auction"] = None
    _finish_action(state)

def _auction_next(state, after_pid):
    auction = state.get("auction")
    if not auction:
        return
    candidates = [
        pid for pid in state["order"]
        if pid in _active(state) and pid not in auction["passed"] and pid != auction.get("high_bidder")
    ]
    if not candidates:
        _settle_auction(state)
        return
    try:
        start = state["order"].index(after_pid)
    except ValueError:
        start = -1
    for step in range(1,len(state["order"])+1):
        pid = state["order"][(start+step)%len(state["order"])]
        if pid in candidates:
            auction["current"] = pid
            state["last_message"] = f"Торги: ход игрока {pid}. Текущая ставка — {auction['high_bid']}."
            return

def _begin_auction(state, pid, space_index):
    state["pending"] = None
    state["auction"] = {"space":space_index,"high_bid":0,"high_bidder":None,"current":pid,"passed":[]}
    state["last_message"] = "Начались торги за «"+SPACES[space_index]["name"]+"». Сделай ставку или пропусти."

def handle_action(state, pid, action, data):
    if pid not in state["accounts"] or state["accounts"][pid]["bankrupt"]:
        return "Ты уже выбыл из этой партии."
    if action not in {
        "monopoly_roll","monopoly_buy","monopoly_pass_buy","monopoly_end_turn",
        "monopoly_bid","monopoly_auction_pass","monopoly_jail_pay",
        "monopoly_build","monopoly_mortgage","monopoly_unmortgage","monopoly_bankrupt",
        "monopoly_trade_offer","monopoly_trade_accept","monopoly_trade_reject",
    }:
        return "Неизвестное действие."
    if action == "monopoly_bankrupt":
        debt = state.get("pending")
        if not debt or debt.get("type")!="debt" or debt.get("payer")!=pid:
            return "Сейчас нет долга, из-за которого можно объявить банкротство."
        return _bankrupt(state,pid,debt.get("payee"))

    auction = state.get("auction")
    if auction:
        if action == "monopoly_bid":
            if auction.get("current") != pid:
                return "Сейчас ставка другого игрока."
            try:
                increment = int(data.get("increment",10))
            except (TypeError,ValueError):
                return "Некорректная ставка."
            if increment not in {10,25,50,100}:
                return "Выбери шаг ставки 10, 25, 50 или 100."
            bid = int(auction["high_bid"])+increment
            if state["accounts"][pid]["cash"] < bid:
                return "Для такой ставки не хватает средств."
            auction["high_bid"] = bid
            auction["high_bidder"] = pid
            _auction_next(state,pid)
            return None
        if action == "monopoly_auction_pass":
            if auction.get("current") != pid:
                return "Сейчас ход другого участника торгов."
            auction["passed"].append(pid)
            _auction_next(state,pid)
            return None
        return "Сначала закончи торги за участок."
    if action in {"monopoly_bid","monopoly_auction_pass"}:
        return "Сейчас торги не идут."

    pending = state.get("pending")
    if action in {"monopoly_buy","monopoly_pass_buy"}:
        if not pending or pending.get("type")!="buy" or pending.get("player")!=pid:
            return "Сейчас нет участка для покупки."
        index = int(pending["space"])
        price = int(pending["price"])
        if action == "monopoly_buy":
            if state["accounts"][pid]["cash"] < price:
                return "Не хватает средств на покупку."
            state["accounts"][pid]["cash"] -= price
            state["properties"][str(index)]["owner"] = pid
            state["pending"] = None
            state["last_message"] = f"Ты купил «{SPACES[index]['name']}» за {price}."
            _finish_action(state)
        else:
            _begin_auction(state,pid,index)
        return None

    if pending and pending.get("type")=="debt":
        if action not in {"monopoly_mortgage","monopoly_unmortgage"}:
            return "Сначала погаси долг: заложи участок или объяви банкротство."
        if pending.get("payer") != pid:
            return "Долг должен погасить другой игрок."

    if not _current(state,pid) and action not in {"monopoly_trade_accept","monopoly_trade_reject"}:
        return "Сейчас ход другого игрока."
    account = state["accounts"][pid]


    if action == "monopoly_trade_offer":
        if state.get("pending") or state.get("auction"):
            return "Сначала закончи текущую покупку, платёж или аукцион."
        if not _current(state,pid):
            return "Предлагать сделки можно только в свой ход."
        if state.get("trade_offer"):
            return "Сначала заверши уже открытую сделку."
        target = str(data.get("to",""))
        if target == pid or target not in _active(state):
            return "Выбери другого активного игрока."
        try:
            give_cash = int(data.get("give_cash",0) or 0)
            request_cash = int(data.get("request_cash",0) or 0)
            give_raw = data.get("give_property")
            request_raw = data.get("request_property")
            give_property = None if give_raw in (None,"","none") else int(give_raw)
            request_property = None if request_raw in (None,"","none") else int(request_raw)
        except (TypeError,ValueError):
            return "Проверь сумму и выбранные участки."
        if min(give_cash,request_cash) < 0 or max(give_cash,request_cash) > 1000000:
            return "Суммы сделки должны быть от 0 до 1 000 000."
        for owner,pindex in ((pid,give_property),(target,request_property)):
            if pindex is not None:
                prop = state["properties"].get(str(pindex))
                if not prop or prop.get("owner") != owner or prop.get("mortgaged"):
                    return "В сделке можно предлагать только свои незаложенные участки."
        if give_cash > state["accounts"][pid]["cash"]:
            return "У тебя не хватает денег для этой сделки."
        if give_property is None and give_cash == 0 and request_property is None and request_cash == 0:
            return "Добавь в сделку хотя бы один участок или платёж."
        state["trade_offer"] = {
            "from": pid, "to": target,
            "give_property": give_property, "request_property": request_property,
            "give_cash": give_cash, "request_cash": request_cash,
        }
        state["last_message"] = "Предложена сделка. Ждём решения второго игрока."
        return None

    if action == "monopoly_trade_reject":
        offer = state.get("trade_offer")
        if not offer or pid not in {offer.get("from"),offer.get("to")}:
            return "Нет сделки, которую можно отклонить."
        state["trade_offer"] = None
        state["last_message"] = "Предложение сделки отклонено."
        return None

    if action == "monopoly_trade_accept":
        offer = state.get("trade_offer")
        if not offer or offer.get("to") != pid:
            return "Нет предложения сделки для тебя."
        from_id = offer.get("from")
        to_id = offer.get("to")
        give_property = offer.get("give_property")
        request_property = offer.get("request_property")
        give_cash = int(offer.get("give_cash",0))
        request_cash = int(offer.get("request_cash",0))
        if from_id not in _active(state) or to_id not in _active(state):
            state["trade_offer"] = None
            return "Один из участников сделки выбыл."
        if state["accounts"][from_id]["cash"] < give_cash or state["accounts"][to_id]["cash"] < request_cash:
            return "У одного из участников уже не хватает денег для сделки."
        for owner,pindex in ((from_id,give_property),(to_id,request_property)):
            if pindex is not None:
                prop = state["properties"].get(str(pindex))
                if not prop or prop.get("owner") != owner or prop.get("mortgaged"):
                    return "Условия сделки изменились. Предложи её заново."
        state["accounts"][from_id]["cash"] -= give_cash
        state["accounts"][to_id]["cash"] += give_cash
        state["accounts"][to_id]["cash"] -= request_cash
        state["accounts"][from_id]["cash"] += request_cash
        if give_property is not None:
            state["properties"][str(give_property)]["owner"] = to_id
        if request_property is not None:
            state["properties"][str(request_property)]["owner"] = from_id
        state["trade_offer"] = None
        state["last_message"] = "Сделка успешно заключена!"
        return None

    if action == "monopoly_roll":
        if state["rolled"] or state["pending"]:
            return "Сначала заверши текущее действие."
        dice = [secrets.randbelow(6)+1,secrets.randbelow(6)+1]
        total = sum(dice)
        double = dice[0]==dice[1]
        state["dice"] = dice
        if account["jail_turns"]:
            if double:
                account["jail_turns"] = 0
                state["last_message"] = "Дубль! Ты вышел из изолятора."
            else:
                account["jail_turns"] -= 1
                if account["jail_turns"] > 0:
                    _next_turn(state,f"Не удалось выйти. Осталось попыток: {account['jail_turns']}.")
                    return None
                if account["cash"] < 50:
                    state["pending"] = {"type":"debt","payer":pid,"payee":None,"amount":50,"reason":"Выход из изолятора","jail_move":total}
                    state["last_message"] = "Последняя попытка не удалась. Нужно оплатить выход — 50."
                    return None
                account["cash"] -= 50
                account["jail_turns"] = 0
                state["last_message"] = "Последняя попытка не удалась. Оплачено 50 за выход."
            state["rolled"] = True
            state["extra_roll"] = False
            state["can_end_turn"] = False
            state["doubles_count"] = 0
            _move_player(state,pid,total)
            if state.get("turn")==pid and not state["pending"]:
                state["can_end_turn"] = True
            return None

        if double:
            state["doubles_count"] += 1
            if state["doubles_count"] >= 3:
                _send_to_jail(state,pid,"Три дубля подряд — отправляйся в изолятор.")
                return None
            state["extra_roll"] = True
        else:
            state["extra_roll"] = False
            state["doubles_count"] = 0
        state["rolled"] = True
        state["can_end_turn"] = False
        _move_player(state,pid,total)
        if state.get("turn")==pid and not state["pending"]:
            state["can_end_turn"] = not state["extra_roll"]
            if state["extra_roll"]:
                state["last_message"] += " Выпал дубль — можешь бросить ещё раз."
        return None

    if action == "monopoly_jail_pay":
        if account["jail_turns"] <= 0:
            return "Ты не находишься в изоляторе."
        if account["cash"] < 50:
            return "Не хватает 50, чтобы оплатить выход."
        account["cash"] -= 50
        account["jail_turns"] = 0
        state["last_message"] = "Ты оплатил выход из изолятора. Бросай кубики."
        return None

    if action == "monopoly_end_turn":
        if state["pending"]:
            return "Сначала заверши все действия этого хода."
        if state["extra_roll"]:
            state["rolled"] = False
            state["dice"] = [0,0]
            state["can_end_turn"] = False
            state["last_message"] = "Дубль — бросай кубики ещё раз."
            return None
        if not state["can_end_turn"]:
            return "Сначала заверши все действия этого хода."
        _next_turn(state)
        return None

    if action == "monopoly_build":
        if state["pending"]:
            return "Сначала заверши покупку или платёж."
        try:
            index = int(data.get("space"))
        except (TypeError,ValueError):
            return "Не удалось определить участок."
        space = SPACES[index] if 0 <= index < len(SPACES) else None
        prop = state["properties"].get(str(index))
        if not space or space["kind"]!="property" or not prop or prop["owner"]!=pid:
            return "Этот участок тебе не принадлежит."
        indexes = _group_indexes(index)
        if not indexes or not all(state["properties"][str(i)]["owner"]==pid for i in indexes):
            return "Чтобы строить, нужно собрать весь цветовой набор."
        if any(state["properties"][str(i)]["mortgaged"] for i in indexes):
            return "Сначала выкупи заложенные участки этого набора."
        group_houses = [state["properties"][str(i)]["houses"] for i in indexes]
        if prop["houses"] >= 5:
            return "На участке уже стоит отель."
        if prop["houses"] > min(group_houses):
            return "Строй равномерно: сначала выровняй дома на всём наборе."
        cost = space["house_cost"]
        if account["cash"] < cost:
            return "Не хватает средств на строительство."
        account["cash"] -= cost
        prop["houses"] += 1
        label = "отель" if prop["houses"]==5 else "дом"
        state["last_message"] = f"На «{space['name']}» построен {label}. Расход: {cost}."
        return None

    if action == "monopoly_mortgage":
        try:
            index = int(data.get("space"))
        except (TypeError,ValueError):
            return "Не удалось определить участок."
        space = SPACES[index] if 0 <= index < len(SPACES) else None
        prop = state["properties"].get(str(index))
        if not space or not prop or prop["owner"]!=pid:
            return "Этот участок тебе не принадлежит."
        if prop["mortgaged"]:
            return "Участок уже заложен."
        if space["kind"]=="property" and any(state["properties"][str(i)]["houses"] for i in _group_indexes(index)):
            return "Сначала нужно продать все дома и отели этого набора."
        value = int(space["price"])//2
        prop["mortgaged"] = True
        account["cash"] += value
        state["last_message"] = f"«{space['name']}» заложен. Получено {value}."
        debt = state.get("pending")
        if debt and debt.get("type")=="debt" and account["cash"] >= debt["amount"]:
            account["cash"] -= debt["amount"]
            payee = debt.get("payee")
            if payee in state["accounts"] and not state["accounts"][payee]["bankrupt"]:
                state["accounts"][payee]["cash"] += debt["amount"]
            state["pending"] = None
            state["last_message"] += f" Долг погашен: {debt['amount']}."
            if debt.get("jail_move"):
                state["accounts"][pid]["jail_turns"] = 0
                state["rolled"] = True
                _move_player(state,pid,int(debt["jail_move"]))
                if state.get("turn")==pid and not state["pending"]:
                    state["can_end_turn"] = True
            else:
                state["can_end_turn"] = not state.get("extra_roll",False)
        return None

    if action == "monopoly_unmortgage":
        try:
            index = int(data.get("space"))
        except (TypeError,ValueError):
            return "Не удалось определить участок."
        space = SPACES[index] if 0 <= index < len(SPACES) else None
        prop = state["properties"].get(str(index))
        if not space or not prop or prop["owner"]!=pid or not prop["mortgaged"]:
            return "Этот участок нельзя выкупить."
        cost = (int(space["price"])*55+99)//100
        if account["cash"] < cost:
            return f"Для выкупа нужно {cost}."
        account["cash"] -= cost
        prop["mortgaged"] = False
        state["last_message"] = f"«{space['name']}» снова активен. Оплачено {cost}."
        return None

    return "Неизвестное действие."
