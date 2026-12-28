"""UGRAX Games web portal routes and lightweight multiplayer rooms."""

import asyncio
import copy
import json
import re
import secrets
import time
from pathlib import Path

from aiohttp import WSMsgType, web
from hide_seek import setup_hide_seek
from monopoly_engine import create_state as _create_monopoly_state, handle_action as _handle_monopoly_action
from classic_games_engine import (
    CLASSIC_GAMES, DUEL_GAMES, GAME_CAPACITIES as CLASSIC_GAME_CAPACITIES,
    create_state as _create_classic_state,
    handle_action as _handle_classic_action,
    safe_state as _classic_safe_state,
    choose_chess_move as _choose_chess_move,
)
from ludo_engine import (
    LudoRuleError,
    create_state as _create_ludo_state,
    legal_tokens as _ludo_legal_tokens,
    move_token as _ludo_move_token,
    roll_dice as _ludo_roll_dice,
)
from territory_engine import (
    TerritoryRuleError,
    create_state as _create_territory_state,
    set_direction as _set_territory_direction,
    step as _step_territory,
)
from pizdabol_engine import (
    CARD_BY_ID as _PIZDABOL_CARD_BY_ID,
    create_state as _create_pizdabol_state,
    handle_action as _handle_pizdabol_action,
    safe_state as _safe_pizdabol_state,
)

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "games.html"
ROOM_TTL = 3 * 60 * 60
MAX_PLAYERS = 2
PARTY_MAX_PLAYERS = 8
PARTY_GAMES = {"mafia", "pizdabol"}
CARD_GAMES = {"pizdabol"}
CARD_GAME_MAX_PLAYERS = 6
THREE_PLAYER_GAMES = {"colorwheel", "blackwhite"}
LUDO_GAMES = {"ludo"}
MONOPOLY_GAMES = {"monopoly"}
MONOPOLY_MAX_PLAYERS = 6
COLLAB_GAMES = {"canvas"}
LOBBY_GAMES = {"lobby"}
SKRIBBL_GAMES = {"skribbl"}
SKRIBBL_DEFAULT_SETTINGS = {
    "players": 8, "rounds": 3, "draw_time": 80,
    "word_count": 3, "hints": 2, "mode": "normal",
    "custom_words": [], "custom_only": False,
}
SKRIBBL_WORDS = [
    "самолёт", "арбуз", "велосипед", "жираф", "подводная лодка",
    "пылесос", "динозавр", "микрофон", "радуга", "пингвин",
    "телескоп", "мороженое", "чемодан", "робот", "попкорн",
    "светофор", "бабочка", "скейтборд", "черепаха", "водопад",
    "пират", "воздушный шар", "ракета", "зубная щётка", "кактус",
    "дракон", "гамбургер", "вертолёт", "акула", "корона",
    "будильник", "фламинго", "гитара", "зонт", "космонавт",
    "клавиатура", "наушники", "часы", "самокат", "снеговик",
    "солнце", "луна", "звезда", "облако", "молния",
    "снежинка", "ракушка", "маяк", "парусник", "корова",
    "слон", "кенгуру", "осьминог", "крокодил", "пчела",
    "улитка", "ёж", "летучая мышь", "барабан", "пианино",
    "скрипка", "труба", "мегафон", "книга", "карандаш",
    "ластик", "линейка", "рюкзак", "коробка", "подарок",
    "свеча", "фонарь", "зеркало", "расчёска", "шляпа",
    "ботинок", "перчатка", "шарф", "пицца", "торт",
    "бутерброд", "банан", "клубника", "ананас", "лимон",
    "тыква", "морковь", "огурец", "пальма", "цветок",
    "гриб", "дерево", "мост", "замок", "башня",
    "пирамида", "вулкан", "остров", "гора", "пещера",
    "палатка", "костёр", "поезд", "трамвай", "автобус",
    "трактор", "лодка", "воздушный змей", "лифт", "эскалатор",
    "мяч", "ракетка", "медаль", "кубок", "свисток",
    "яблоко",
    "груша",
    "апельсин",
    "персик",
    "арбузный ломтик",
    "виноград",
    "вишня",
    "малина",
    "черника",
    "кокос",
    "манго",
    "киви",
    "гранат",
    "авокадо",
    "перец",
    "помидор",
    "картошка",
    "лук",
    "чеснок",
    "капуста",
    "брокколи",
    "баклажан",
    "редиска",
    "кукуруза",
    "горох",
    "фасоль",
    "хлеб",
    "сыр",
    "колбаса",
    "яичница",
    "блин",
    "пельмени",
    "суп",
    "каша",
    "сосиска",
    "мед",
    "варенье",
    "шоколад",
    "конфета",
    "печенье",
    "пончик",
    "вафля",
    "пирог",
    "кекс",
    "чашка",
    "ложка",
    "вилка",
    "тарелка",
    "кастрюля",
    "сковорода",
    "чайник",
    "бутылка",
    "стакан",
    "термос",
    "салфетка",
    "полотенце",
    "мыло",
    "шампунь",
    "зубная паста",
    "зубная щётка",
    "ведро",
    "швабра",
    "метла",
    "пылесос",
    "утюг",
    "стиральная машина",
    "холодильник",
    "микроволновка",
    "тостер",
    "вентилятор",
    "телевизор",
    "пульт",
    "телефон",
    "планшет",
    "монитор",
    "мышка",
    "принтер",
    "флешка",
    "зарядка",
    "лампочка",
    "розетка",
    "провод",
    "набор ключей",
    "молоток",
    "отвёртка",
    "пила",
    "лопата",
    "грабли",
    "лейка",
    "гвоздь",
    "шуруп",
    "рулетка",
    "ножницы",
    "скотч",
    "клей",
    "кисточка",
    "краски",
    "палитра",
    "мел",
    "маркер",
    "тетрадь",
    "дневник",
    "учебник",
    "пенал",
    "линейка",
    "глобус",
    "карта",
    "компас",
    "бинокль",
    "лупа",
    "очки",
    "зубной врач",
    "шприц",
    "пластырь",
    "градусник",
    "бинт",
    "аптечка",
    "маска",
    "шлем",
    "каска",
    "куртка",
    "пальто",
    "футболка",
    "рубашка",
    "свитер",
    "джинсы",
    "брюки",
    "юбка",
    "платье",
    "кроссовки",
    "сапоги",
    "сандалии",
    "шлёпанцы",
    "кепка",
    "шапка",
    "косынка",
    "галстук",
    "ремень",
    "чемодан",
    "сумка",
    "кошелёк",
    "зонт",
    "часы",
    "браслет",
    "кольцо",
    "ожерелье",
    "серьги",
    "коробка передач",
    "велосипедный шлем",
    "скейтборд",
    "ролики",
    "лыжи",
    "сноуборд",
    "коньки",
    "санки",
    "снегокат",
    "теннисный мяч",
    "баскетбольное кольцо",
    "футбольные ворота",
    "шахматная доска",
    "шахматный конь",
    "шашки",
    "домино",
    "кубик Рубика",
    "йо-йо",
    "воздушный змей",
    "мыльные пузыри",
    "качели",
    "горка",
    "карусель",
    "колесо обозрения",
    "американские горки",
    "песочные часы",
    "копилка",
    "сейф",
    "замочная скважина",
    "дверь",
    "окно",
    "балкон",
    "лестница",
    "крыша",
    "труба",
    "забор",
    "ворота",
    "скамейка",
    "фонтан",
    "качалка",
    "почтовый ящик",
    "светофор",
    "дорожный знак",
    "зебра",
    "семафор",
    "остановка",
    "вокзал",
    "аэропорт",
    "самолёт",
    "вертолёт",
    "воздушный шар",
    "дирижабль",
    "ракета",
    "спутник",
    "космический корабль",
    "луноход",
    "подводная лодка",
    "корабль",
    "парусная лодка",
    "якорь",
    "спасательный круг",
    "маяк",
    "мост",
    "туннель",
    "метро",
    "поезд",
    "электричка",
    "паровоз",
    "вагон",
    "автобус",
    "троллейбус",
    "трамвай",
    "такси",
    "грузовик",
    "пожарная машина",
    "скорая помощь",
    "полицейская машина",
    "экскаватор",
    "бульдозер",
    "кран",
    "бетономешалка",
    "трактор",
    "комбайн",
    "мотоцикл",
    "мопед",
    "самокат",
    "тележка",
    "детская коляска",
    "санки",
    "лодочный мотор",
    "паровозный свисток",
    "шлагбаум",
    "колесо",
    "кошка",
    "собака",
    "щенок",
    "котёнок",
    "лошадь",
    "жеребёнок",
    "корова",
    "телёнок",
    "бык",
    "овца",
    "баран",
    "коза",
    "свинья",
    "поросёнок",
    "курица",
    "петух",
    "цыплёнок",
    "утка",
    "гусь",
    "индюк",
    "кролик",
    "заяц",
    "белка",
    "ёж",
    "лиса",
    "волк",
    "медведь",
    "лось",
    "олень",
    "кабан",
    "тигр",
    "лев",
    "слон",
    "жираф",
    "зебра",
    "носорог",
    "бегемот",
    "обезьяна",
    "горилла",
    "кенгуру",
    "коала",
    "панда",
    "верблюд",
    "лама",
    "ламантин",
    "дельфин",
    "кит",
    "акула",
    "скат",
    "осьминог",
    "кальмар",
    "краб",
    "рак",
    "омар",
    "морская звезда",
    "медуза",
    "морской конёк",
    "черепаха",
    "крокодил",
    "аллигатор",
    "лягушка",
    "жаба",
    "ящерица",
    "хамелеон",
    "змея",
    "удав",
    "питон",
    "попугай",
    "ворона",
    "голубь",
    "воробей",
    "сова",
    "орёл",
    "сокол",
    "павлин",
    "страус",
    "пингвин",
    "фламинго",
    "лебедь",
    "аист",
    "дятел",
    "синица",
    "чайка",
    "ласточка",
    "колибри",
    "летучая мышь",
    "бабочка",
    "стрекоза",
    "пчела",
    "оса",
    "муравей",
    "паук",
    "жук",
    "божья коровка",
    "кузнечик",
    "сверчок",
    "комар",
    "муха",
    "гусеница",
    "улитка",
    "одуванчик",
    "ромашка",
    "роза",
    "тюльпан",
    "подсолнух",
    "мак",
    "лилия",
    "кактус",
    "папоротник",
    "ёлка",
    "сосна",
    "берёза",
    "дуб",
    "клён",
    "пальма",
    "лиана",
    "мох",
    "гриб",
    "белый гриб",
    "мухомор",
    "лес",
    "поле",
    "луг",
    "пустыня",
    "джунгли",
    "гора",
    "вулкан",
    "водопад",
    "река",
    "озеро",
    "море",
    "океан",
    "остров",
    "пляж",
    "пещера",
    "скала",
    "ледник",
    "айсберг",
    "радуга",
    "гроза",
    "снегопад",
    "метель",
    "торнадо",
    "ураган",
    "землетрясение",
    "сосулька",
    "снежинка",
    "лужа",
    "облако",
    "туман",
    "солнце",
    "полумесяц",
    "комета",
    "созвездие",
    "планета",
    "Сатурн",
    "Земля",
    "Марс",
    "галактика",
    "телескоп",
    "дом",
    "замок",
    "дворец",
    "небоскрёб",
    "хижина",
    "иглу",
    "палатка",
    "мельница",
    "башня",
    "пирамида",
    "крепость",
    "церковь",
    "мечеть",
    "музей",
    "библиотека",
    "школа",
    "больница",
    "магазин",
    "кафе",
    "ресторан",
    "цирк",
    "театр",
    "кинотеатр",
    "стадион",
    "бассейн",
    "зоопарк",
    "аквариум",
    "парк",
    "детская площадка",
    "ферма",
    "пожарная станция",
    "полицейский участок",
    "почта",
    "банк",
    "отель",
    "гостиница",
    "вышка",
    "радиотарелка",
    "антенна",
    "флаг",
    "корона",
    "меч",
    "щит",
    "лук",
    "стрела",
    "копьё",
    "волшебная палочка",
    "волшебная шляпа",
    "метла ведьмы",
    "сундук",
    "пиратский корабль",
    "сокровище",
    "монета",
    "медаль",
    "кубок",
    "коробка подарка",
    "праздничный торт",
    "свечи",
    "гирлянда",
    "ёлочная игрушка",
    "снеговик",
    "снежная крепость",
    "снежный шар",
    "сани Деда Мороза",
    "тыква-фонарь",
    "маскарадная маска",
    "марионетка",
    "кукла",
    "плюшевый мишка",
    "робот",
    "андроид",
    "инопланетянин",
    "пришелец",
    "динозавр",
    "дракон",
    "единорог",
    "фея",
    "гном",
    "тролль",
    "привидение",
    "вампир",
    "оборотень",
    "русалка",
    "кентавр",
    "циклоп",
    "снежный человек",
    "йети",
    "зомби",
    "рыцарь",
    "король",
    "королева",
    "принцесса",
    "принц",
    "пират",
    "пожарный",
    "врач",
    "учитель",
    "повар",
    "строитель",
    "пилот",
    "космонавт",
    "почтальон",
    "художник",
    "музыкант",
    "фотограф",
    "садовник",
    "рыбак",
    "парикмахер",
    "спортсмен",
    "клоун",
    "жонглёр",
    "фокусник",
    "танцор",
    "певец",
    "барабанщик",
    "скрипач",
    "гитарист",
    "дирижёр",
    "аквалангист",
    "альпинист",
    "зонт в луже",
    "кошка на дереве",
    "собака с косточкой",
    "пингвин на льдине",
    "рыбак на берегу",
    "человек с зонтом",
    "человек на велосипеде",
    "человек на скейтборде",
    "человек с воздушным шаром",
    "человек в палатке",
    "поезд в тоннеле",
    "корабль в море",
    "самолёт в облаках",
    "ракета на старте",
    "машина на парковке",
    "дом на дереве",
    "замок на горе",
    "остров с пальмой",
    "солнце за облаком",
    "луна и звёзды",
    "подарок с бантом",
    "торт со свечами",
    "чашка горячего чая",
    "бутерброд с сыром",
    "мороженое в рожке",
    "арбуз с дольками",
    "пицца с грибами",
    "чайник на плите",
    "рыба на сковороде",
    "блин с вареньем",
    "гитара у костра",
    "книга на столе",
    "ключ в замке",
    "ботинок со шнурками",
    "часы с кукушкой",
    "корабельный якорь",
    "парус на ветру",
    "мяч в воротах",
    "баскетбольный мяч в кольце",
    "шахматный ферзь",
]

SKRIBBL_VERB_ENDING_RE = re.compile(r"(?:ать|ять|ить|еть|уть|оть|ыть|ти|чь|ться)$", re.IGNORECASE)
SKRIBBL_NONVERB_EXCEPTIONS = {
    "йети", "мечеть", "почти", "опять", "путь", "ночь", "мать", "кровать",
    "печать", "печь", "память", "дочь", "речь", "сеть", "суть", "жуть",
    "муть", "хоть", "чуть", "кстати", "девять", "пять", "десять",
    "двадцать", "тридцать", "четырнадцать", "пятнадцать", "шестнадцать",
    "семнадцать", "восемнадцать", "девятнадцать", "рать", "благодать",
}
SKRIBBL_FINITE_VERB_FORMS = {
    "может", "значит", "говорят", "идет", "дает", "скажем", "есть",
    "кажется", "разумеется", "пошел", "пришел", "нашел", "бывало", "устало",
}


def _is_skribbl_verb_word(word):
    normalized = str(word).strip().casefold().replace("ё", "е")
    if not normalized:
        return False
    if normalized in SKRIBBL_NONVERB_EXCEPTIONS:
        return False
    if normalized in SKRIBBL_FINITE_VERB_FORMS:
        return True
    tokens = re.findall(r"[а-я]+", normalized)
    return any(
        token not in SKRIBBL_NONVERB_EXCEPTIONS and SKRIBBL_VERB_ENDING_RE.search(token)
        for token in tokens
    )


def _load_skribbl_word_bank():
    word_file = BASE_DIR / "assets" / "words" / "skribbl_words_ru.txt"
    try:
        extra_words = word_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        extra_words = []
    unique = {}
    for raw_word in list(SKRIBBL_WORDS) + extra_words:
        word = str(raw_word).strip().casefold()
        if _is_skribbl_verb_word(word):
            continue
        normalized = re.sub(r"[^a-zа-я0-9]+", "", word.replace("ё", "е"))
        if normalized and normalized not in unique:
            unique[normalized] = word
    return list(unique.values())


SKRIBBL_WORDS = _load_skribbl_word_bank()
TWO_PLAYER_GAMES = {"ttt", "rps", "dice", "coin", "animal", "memory", "four", "battleship", "territory", "chess", "checkers", "blockblast", "strawberry"}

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

ANIMAL_NAMES_DATA = json.loads((BASE_DIR / "animal_names_ru.json").read_text(encoding="utf-8"))
ANIMALS = list(ANIMAL_NAMES_DATA.get("animals") or [])
if len(ANIMALS) < 2:
    ANIMALS = [
        "🐶 Собака", "🐱 Кошка", "🐻 Медведь", "🦊 Лиса", "🐺 Волк",
        "🐰 Кролик", "🐴 Лошадь", "🐮 Корова", "🐷 Свинья", "🐸 Лягушка",
        "🦁 Лев", "🐯 Тигр", "🐘 Слон", "🦒 Жираф", "🐼 Панда",
        "🐧 Пингвин", "🦉 Сова", "🦅 Орёл", "🐬 Дельфин", "🦈 Акула",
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

# Index 0 is the green zero sector; sectors 1–12 follow after it.
COLOR_WHEEL_SECTOR_COLORS = [
    "green", "red", "black", "red", "green", "black", "red",
    "green", "black", "red", "green", "black", "red",
]

ROOMS = {}
ROOM_LOCKS = {}
_TTT_AI_LAST_MOVE_BY_POSITION = {}
TERRITORY_TASKS = {}
CHESS_AI_STYLES = ("development", "central", "aggressive", "flank", "solid")
CHESS_AI_RECENT_STYLES = []
CHESS_AI_TASKS = {}
SKRIBBL_TASKS = {}
WS_SEND_LOCKS = {}
WS_SEND_QUEUES = {}
WS_SEND_TASKS = {}


def _now():
    return time.time()


def _cleanup_expired():
    now = _now()
    expired_rooms = []
    for room_id, room in tuple(ROOMS.items()):
        if now - room.get("last_active", room["created"]) <= ROOM_TTL:
            continue
        # A room with a live socket is still in use even if nobody has acted
        # recently. Start its inactivity window again when it becomes idle.
        if any(
            player.get("ws") is not None and not player["ws"].closed
            for player in room.get("players", [])
        ):
            room["last_active"] = now
            continue
        expired_rooms.append(room_id)
    for room_id in expired_rooms:
        task = TERRITORY_TASKS.pop(room_id, None)
        if task is not None:
            task.cancel()
        skribbl_task = SKRIBBL_TASKS.pop(room_id, None)
        if skribbl_task is not None:
            skribbl_task.cancel()
        ROOMS.pop(room_id, None)
        ROOM_LOCKS.pop(room_id, None)


def _new_id(length=7):
    return secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:length].upper()


def _initial_game_state(game):
    """Return a clean state for a new round without replacing the party."""
    if game in LOBBY_GAMES or game in CLASSIC_GAMES or game in CARD_GAMES:
        return {"phase": "lobby"}
    if game in SKRIBBL_GAMES:
        return {
            "phase": "lobby", "round": 0, "turn_index": -1,
            "drawer": None, "word": "", "choices": [], "strokes": [],
            "redo_strokes": [], "background": "#ffffff",
            "scores": {}, "guessed": [], "chat": [], "revealed_positions": [],
            "used_words": [],
            "deadline": None, "started_at": None, "round_result": "",
            "settings": dict(SKRIBBL_DEFAULT_SETTINGS),
        }
    if game == "strawberry":
        return {"phase": "setup", "poison": {}, "ready": [], "turn": None, "poison_counts": {}, "eaten": {}, "revealed": {}}
    if game == "ttt":
        return {"board": [None] * 9, "turn": "X", "winner": None}
    if game == "four":
        return {"board": [[None] * 7 for _ in range(6)], "turn": None, "moves": 0}
    if game == "blockblast":
        return {"round": 1, "pieces": [], "boards": {}, "scores": {}, "used": {}, "finished_players": []}
    if game == "battleship":
        return {
            "phase": "placing", "placements": {}, "ready": {},
            "boards": {}, "shots": [], "turn": None,
        }
    if game == "colorwheel":
        return {
            "phase": "choose", "round": 1, "total_rounds": 10,
            "match_id": _new_id(8), "picks": {}, "scores": {},
            "round_awards": {}, "result_color": None,
            "result_slot": None, "last_result": None,
        }
    if game == "blackwhite":
        return {
            "phase": "choose", "match_id": _new_id(8),
            "picks": {}, "scores": {}, "result_color": None,
            "round_picks": {},
        }
    if game in MONOPOLY_GAMES:
        return {"phase": "lobby"}
    if game == "ludo":
        return {"phase": "lobby", "order": [], "turn": None, "dice": None, "tokens": {}, "last_message": "", "last_roll": None}
    if game == "territory":
        return {"phase": "lobby", "width": 72, "height": 42, "order": [], "cells": [], "heads": {}, "directions": {}, "trails": {}, "alive": {}, "tick": 0, "last_message": "Ожидаем второго игрока."}
    if game == "rps":
        return {"picks": {}}
    if game == "dice":
        return {"rolls": {}}
    if game == "coin":
        return {"picks": {}, "result": None}
    if game == "animal":
        # Use up to 20 names; the fallback above protects game switching if the file is incomplete.
        animals = secrets.SystemRandom().sample(ANIMALS, min(20, len(ANIMALS)))
        return {
            "animals": animals,
            "remaining": list(range(20)),
            "secret": None,
            "last_answer": None,
            "last_guess": "",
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
    if game == "canvas":
        return {"strokes": []}
    return {}


# Block Blast uses a shared three-piece tray so both players receive identical shapes.
BLOCKBLAST_SHAPES = (
    ((0, 0),),
    ((0, 0), (0, 1)),
    ((0, 0), (1, 0)),
    ((0, 0), (0, 1), (0, 2)),
    ((0, 0), (1, 0), (2, 0)),
    ((0, 0), (0, 1), (0, 2), (0, 3)),
    ((0, 0), (1, 0), (2, 0), (3, 0)),
    ((0, 0), (0, 1), (1, 0), (1, 1)),
    ((0, 0), (1, 0), (1, 1)),
    ((0, 1), (1, 0), (1, 1)),
    ((0, 0), (0, 1), (1, 1)),
    ((0, 0), (1, 0), (1, 1), (2, 1)),
    ((0, 1), (1, 1), (2, 0), (2, 1)),
    ((0, 0), (1, 0), (2, 0), (2, 1)),
    ((0, 0), (0, 1), (0, 2), (1, 1)),
    ((0, 1), (1, 0), (1, 1), (1, 2)),
    ((0, 0), (1, 0), (2, 0), (2, 1), (2, 2)),
    ((0, 0), (0, 1), (0, 2), (1, 0), (2, 0)),
    ((0, 0), (0, 1), (1, 1), (1, 2)),
    ((0, 1), (1, 0), (1, 1), (2, 0)),
)


def _blockblast_can_place(board, shape, row, col):
    for dr, dc in shape:
        r, c = row + dr, col + dc
        if not (0 <= r < 8 and 0 <= c < 8) or board[r * 8 + c]:
            return False
    return True


def _blockblast_has_move(board, pieces, used):
    for slot, shape_id in enumerate(pieces):
        if slot in used:
            continue
        shape = BLOCKBLAST_SHAPES[shape_id]
        height = max(point[0] for point in shape) + 1
        width = max(point[1] for point in shape) + 1
        for row in range(8 - height + 1):
            for col in range(8 - width + 1):
                if _blockblast_can_place(board, shape, row, col):
                    return True
    return False


def _blockblast_finish_match(room):
    state = room["state"]
    players = [player for player in room["players"] if not player.get("bot")]
    ranked = sorted(players, key=lambda player: state["scores"].get(player["id"], 0), reverse=True)
    if room.get("solo_mode") and ranked:
        _set_result(room, ranked[0]["id"], text=f'Игра окончена! Твой результат: {state["scores"].get(ranked[0]["id"], 0)} очков.')
    elif not ranked:
        _set_result(room, draw=True, text="Партия завершена.")
    elif len(ranked) < 2 or state["scores"].get(ranked[0]["id"], 0) == state["scores"].get(ranked[-1]["id"], 0):
        _set_result(room, draw=True, text="Ничья! Очки игроков совпали.")
    else:
        winner = ranked[0]
        _set_result(room, winner["id"], text=f'{winner["name"]} победил в Block Blast!')
    state["phase"] = "finished"


def _blockblast_advance(room, player_id):
    """Advance the shared tray together, or keep solo mode independent."""
    state = room["state"]
    active_ids = [p["id"] for p in room["players"] if not p.get("bot")]
    if state.get("shared_board"):
        if active_ids and all(pid in state.setdefault("finished_players", []) for pid in active_ids):
            _blockblast_finish_match(room)
            return
        used = state.setdefault("used", {}).setdefault(player_id, [])
        pieces = state.get("pieces", [])
        if len(used) < len(pieces):
            return
        next_round = int(state.get("round", 1)) + 1
        round_pieces = state.setdefault("round_pieces", {})
        next_pieces = round_pieces.get(str(next_round))
        if next_pieces is None:
            next_pieces = [secrets.randbelow(len(BLOCKBLAST_SHAPES)) for _ in range(3)]
            round_pieces[str(next_round)] = next_pieces
        state["round"] = next_round
        state["active_drags"] = {}
        state["pieces"] = list(next_pieces)
        shared_used = []
        for pid in active_ids:
            state.setdefault("player_rounds", {})[pid] = next_round
            state.setdefault("pieces_by_player", {})[pid] = list(next_pieces)
            state.setdefault("used", {})[pid] = shared_used
        board = state["boards"][active_ids[0]]
        if not _blockblast_has_move(board, next_pieces, []):
            state["finished_players"] = list(active_ids)
            for pid in active_ids:
                state["used"][pid] = list(range(len(next_pieces)))
            _blockblast_finish_match(room)
        return
    if player_id in state.setdefault("finished_players", []):
        if active_ids and all(pid in state["finished_players"] for pid in active_ids):
            _blockblast_finish_match(room)
        return
    pieces = state.setdefault("pieces_by_player", {}).get(player_id, state.get("pieces", []))
    used = state.setdefault("used", {}).setdefault(player_id, [])
    if len(used) < len(pieces):
        return
    next_round = int(state.setdefault("player_rounds", {}).get(player_id, 1)) + 1
    round_pieces = state.setdefault("round_pieces", {})
    next_pieces = round_pieces.get(str(next_round))
    if next_pieces is None:
        next_pieces = [secrets.randbelow(len(BLOCKBLAST_SHAPES)) for _ in range(3)]
        round_pieces[str(next_round)] = next_pieces
    state["player_rounds"][player_id] = next_round
    state["pieces_by_player"][player_id] = list(next_pieces)
    state["used"][player_id] = []
    if not _blockblast_has_move(state["boards"][player_id], next_pieces, []):
        state["finished_players"].append(player_id)
        state["used"][player_id] = list(range(len(next_pieces)))
    if active_ids and all(pid in state["finished_players"] for pid in active_ids):
        _blockblast_finish_match(room)



def _start_blockblast(room):
    player_ids = [player["id"] for player in room["players"] if not player.get("bot")]
    expected_players = 1 if room.get("solo_mode") else 2
    if len(player_ids) != expected_players:
        return "Для одиночного Block Blast нужен один игрок." if expected_players == 1 else "Для Block Blast нужны ровно два игрока."
    room["state"] = _initial_game_state("blockblast")
    state = room["state"]
    first_pieces = [secrets.randbelow(len(BLOCKBLAST_SHAPES)) for _ in range(3)]
    state["pieces"] = list(first_pieces)
    state["round_pieces"] = {"1": list(first_pieces)}
    state["player_rounds"] = {pid: 1 for pid in player_ids}
    state["pieces_by_player"] = {pid: list(first_pieces) for pid in player_ids}
    state["scores"] = {pid: 0 for pid in player_ids}
    state["finished_players"] = []
    state["active_drags"] = {}
    if room.get("solo_mode"):
        state["boards"] = {pid: [0] * 64 for pid in player_ids}
        state["used"] = {pid: [] for pid in player_ids}
        state["shared_board"] = False
    else:
        shared_board = [0] * 64
        shared_used = []
        state["boards"] = {pid: shared_board for pid in player_ids}
        state["used"] = {pid: shared_used for pid in player_ids}
        state["shared_board"] = True
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []
    return None



def _new_room(game):
    _cleanup_expired()
    room_id = _new_id()
    while room_id in ROOMS:
        room_id = _new_id()
    room = {
        "id": room_id,
        "game": game,
        "game_revision": 0,
        "created": _now(),
        "last_active": _now(),
        "players": [],
        "host": None,
        "is_public": True,
        "max_players": (
            SKRIBBL_DEFAULT_SETTINGS["players"] if game in SKRIBBL_GAMES
            else CARD_GAME_MAX_PLAYERS if game in CARD_GAMES
            else PARTY_MAX_PLAYERS if game in (PARTY_GAMES | COLLAB_GAMES | LOBBY_GAMES)
            else MONOPOLY_MAX_PLAYERS if game in MONOPOLY_GAMES
            else CLASSIC_GAME_CAPACITIES.get(game, MAX_PLAYERS) if game in CLASSIC_GAMES
            else 4 if game in LUDO_GAMES else (3 if game in THREE_PLAYER_GAMES else (2 if game == "blockblast" else MAX_PLAYERS))
        ),
        "started": False,
        "finished": False,
        "rematch_ready": [],
        "state": _initial_game_state(game),
    }
    ROOMS[room_id] = room
    ROOM_LOCKS[room_id] = asyncio.Lock()
    return room




def _switch_room_game(room, game):
    """Restart the current room as another game without changing its players or invite code."""
    allowed = TWO_PLAYER_GAMES | PARTY_GAMES | THREE_PLAYER_GAMES | LUDO_GAMES | CLASSIC_GAMES | MONOPOLY_GAMES | COLLAB_GAMES | LOBBY_GAMES | SKRIBBL_GAMES
    if game not in allowed:
        return "Неизвестная игра."
    if room.get("ai_mode"):
        return "Лобби с ИИ нельзя переключить в общую комнату."
    # Keep participant records and live WebSocket objects across game setup.
    participants_before_switch = list(room.get("players", []))
    if room.get("solo_ai_mode"):
        room["players"] = [player for player in room.get("players", []) if not player.get("bot")]
        room["solo_ai_mode"] = False
        room.pop("ai_difficulty", None)
        if room.get("host") not in {player["id"] for player in room["players"]}:
            room["host"] = room["players"][0]["id"] if room["players"] else None
    elif any(player.get("bot") for player in room.get("players", [])):
        return "Лобби с ИИ нельзя переключить в общую комнату."
    capacity = (
        SKRIBBL_DEFAULT_SETTINGS["players"] if game in SKRIBBL_GAMES
        else CARD_GAME_MAX_PLAYERS if game in CARD_GAMES
        else PARTY_MAX_PLAYERS if game in (PARTY_GAMES | COLLAB_GAMES | LOBBY_GAMES)
        else MONOPOLY_MAX_PLAYERS if game in MONOPOLY_GAMES
        else CLASSIC_GAME_CAPACITIES.get(game, MAX_PLAYERS) if game in CLASSIC_GAMES
        else 4 if game in LUDO_GAMES
        else 3 if game in THREE_PLAYER_GAMES
        else 2 if game == "blockblast"
        else MAX_PLAYERS
    )
    if len(room["players"]) > capacity:
        return f"В этой игре максимум {capacity} игрока. В лобби сейчас {len(room['players'])}."

    old_task = TERRITORY_TASKS.pop(room["id"], None)
    if old_task is not None:
        old_task.cancel()
    old_skribbl_task = SKRIBBL_TASKS.pop(room["id"], None)
    if old_skribbl_task is not None:
        old_skribbl_task.cancel()

    room["game"] = game
    room["game_revision"] = room.get("game_revision", 0) + 1
    room["max_players"] = capacity
    room["state"] = _initial_game_state(game)
    room["started"] = False
    room["finished"] = False
    room["rematch_ready"] = []

    if game in COLLAB_GAMES:
        room["started"] = True
    elif game in TWO_PLAYER_GAMES and game != "animal" and len(room["players"]) == 2:
        if game == "blockblast":
            _start_blockblast(room)
        elif game in DUEL_GAMES:
            _start_classic(room)
        elif game == "territory":
            _start_territory(room)
            _ensure_territory_loop(room["id"])
        elif game == "memory":
            _start_memory(room)
        elif game == "battleship":
            _start_battleship(room)
        elif game == "animal":
            # The host can be either chooser or guesser in a fresh animal game.
            secrets.SystemRandom().shuffle(room["players"])
            room["started"] = True
        elif game == "four":
            first, second = room["players"]
            room["state"]["turn"] = first["id"]
            room["state"]["marks"] = {first["id"]: 0, second["id"]: 1}
            room["started"] = True
        else:
            room["started"] = True

    # Defensive invariant: game initializers must not silently drop a human.
    current_ids = {player.get("id") for player in room.get("players", [])}
    missing_participants = [
        player for player in participants_before_switch
        if player.get("id") not in current_ids and not player.get("bot")
    ]
    if missing_participants:
        previous_ids = {player.get("id") for player in participants_before_switch}
        room["players"] = participants_before_switch + [
            player for player in room.get("players", [])
            if player.get("id") not in previous_ids
        ]

    room["last_active"] = _now()
    return None

def _player(room, player_id):
    for player in room["players"]:
        if player["id"] == player_id:
            return player
    return None


def _safe_state(room, player_id):
    state = dict(room["state"])
    game = room["game"]
    if game in CLASSIC_GAMES:
        state = _classic_safe_state(game, room["state"], player_id)

    if game in CARD_GAMES:
        state = _safe_pizdabol_state(room["state"], player_id)

    if game == "strawberry":
        raw = room["state"]
        state.pop("poison", None)
        # Send field data from this player's perspective. This avoids relying
        # on client-side player-id map lookups to decide which board was hit.
        opponent = next((p.get("id") for p in room.get("players", [])
                         if p.get("id") != player_id and not p.get("bot")), None)
        state["my_poison"] = list(raw.get("poison", {}).get(player_id, []))
        eaten = raw.get("eaten", {})
        revealed = raw.get("revealed", {})
        state["my_eaten"] = list(eaten.get(player_id, []))
        state["opponent_eaten"] = list(eaten.get(opponent, [])) if opponent is not None else []
        state["my_revealed"] = dict(revealed.get(player_id, {}))
        state["opponent_revealed"] = dict(revealed.get(opponent, {})) if opponent is not None else {}
    if game == "memory":
        raw = room["state"]
        visible = set(raw.get("matched", [])) | set(raw.get("opened", []))
        state["cards"] = [
            card if index in visible else None
            for index, card in enumerate(raw.get("cards", []))
        ]

    if game == "blockblast":
        raw = room["state"]
        state["round"] = raw.get("player_rounds", {}).get(player_id, raw.get("round", 1))
        state["pieces"] = list(raw.get("pieces_by_player", {}).get(player_id, raw.get("pieces", [])))
        state["active_drags"] = {str(slot): dict(drag) for slot, drag in raw.get("active_drags", {}).items()}
        state["shared_board"] = bool(raw.get("shared_board"))

    if game in SKRIBBL_GAMES:
        raw = room["state"]
        settings = raw.get("settings", SKRIBBL_DEFAULT_SETTINGS)
        word = str(raw.get("word", ""))
        drawer_id = raw.get("drawer")
        phase = raw.get("phase")
        state.pop("word", None)
        state.pop("choices", None)
        state["my_word"] = word if player_id == drawer_id and phase in {"drawing", "round_end", "finished"} else None
        state["my_choices"] = list(raw.get("choices", [])) if player_id == drawer_id and phase == "choosing" else []
        state["my_guessed"] = player_id in raw.get("guessed", [])
        state["guessers_count"] = len(raw.get("guessed", []))
        state["drawer_name"] = next((p["name"] for p in room["players"] if p["id"] == drawer_id), "")
        state["settings"] = dict(settings)
        if phase in {"round_end", "finished"}:
            state["word"] = word
            state["word_mask"] = word
        else:
            revealed = set(raw.get("revealed_positions", []))
            if settings.get("mode") == "hidden" and not revealed:
                state["word_mask"] = "СЛОВО СКРЫТО"
            else:
                state["word_mask"] = "".join(
                    char if char == " " or char in "-'" or index in revealed else "_"
                    for index, char in enumerate(word)
                )
        state["chat"] = list(raw.get("chat", [])[-50:])

    if game == "battleship":
        raw = room["state"]
        boards = raw.get("boards", {})
        placements = raw.get("placements", {})
        ready = raw.get("ready", {})
        shots = raw.get("shots", [])
        own_placements = [list(ship) for ship in placements.get(player_id, [])]
        state.pop("boards", None)
        state.pop("shots", None)
        state.pop("placements", None)
        state.pop("ready", None)
        state["my_placements"] = own_placements
        state["my_ship_groups"] = own_placements
        state["my_ships"] = list(boards.get(
            player_id, [cell for ship in own_placements for cell in ship]
        ))
        state["placement_ready"] = bool(ready.get(player_id))
        state["ready_count"] = sum(1 for value in ready.values() if value)
        state["my_incoming"] = [
            {"index": shot["index"], "hit": shot["hit"]}
            for shot in shots if shot["target"] == player_id
        ]
        state["my_attacks"] = [
            {"index": shot["index"], "hit": shot["hit"]}
            for shot in shots if shot["by"] == player_id
        ]
        incoming_hits = {
            shot["index"] for shot in shots
            if shot["target"] == player_id and shot["hit"]
        }
        outgoing_hits = {
            shot["index"] for shot in shots
            if shot["by"] == player_id and shot["hit"]
        }
        opponent_id = next(
            (participant["id"] for participant in room["players"] if participant["id"] != player_id),
            None,
        )
        state["my_incoming_sunk_ships"] = [
            list(ship) for ship in placements.get(player_id, [])
            if ship and all(cell in incoming_hits for cell in ship)
        ]
        state["my_sunk_enemy_ships"] = [
            list(ship) for ship in placements.get(opponent_id, [])
            if opponent_id and ship and all(cell in outgoing_hits for cell in ship)
        ]
        state["my_turn"] = raw.get("turn") == player_id

    if game == "colorwheel":
        raw_picks = room["state"].get("picks", {})
        state.pop("picks", None)
        state["my_pick"] = raw_picks.get(player_id)
        state["picks_count"] = len(raw_picks)
        state["round_picks"] = dict(raw_picks) if room["state"].get("phase") == "reveal" else {}

    if game == "blackwhite":
        raw_picks = room["state"].get("picks", {})
        state.pop("picks", None)
        state["my_pick"] = raw_picks.get(player_id)
        state["picks_count"] = len(raw_picks)
        state["round_picks"] = dict(raw_picks) if room["state"].get("phase") == "reveal" else {}

    if game == "ludo":
        raw = room["state"]
        dice = raw.get("dice")
        state["legal_tokens"] = _ludo_legal_tokens(raw, player_id) if raw.get("turn") == player_id and dice else []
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
            "online": bool(p.get("bot") or (p.get("ws") is not None and not p["ws"].closed)),
            "bot": bool(p.get("bot")),
            "ready": bool(p.get("lobby_ready", False)),
        }
        if game == "battleship":
            item["ships_placed"] = len(room["state"].get("placements", {}).get(p["id"], []))
            item["placement_ready"] = bool(room["state"].get("ready", {}).get(p["id"]))
        if game == "mafia":
            item["alive"] = bool(room["state"].get("alive", {}).get(p["id"], True))
        if game == "crocodile":
            item["score"] = room["state"].get("scores", {}).get(p["id"], 0)
        if game in SKRIBBL_GAMES:
            item["score"] = room["state"].get("scores", {}).get(p["id"], 0)
        if game == "colorwheel":
            item["score"] = room["state"].get("scores", {}).get(p["id"], 0)
        if game in {"blackwhite", "memory"}:
            item["score"] = room["state"].get("scores", {}).get(p["id"], 0)
        if game == "territory":
            order = room["state"].get("order", [])
            item["alive"] = bool(room["state"].get("alive", {}).get(p["id"], True))
            item["territory"] = sum(1 for value in room["state"].get("cells", []) if value == order.index(p["id"]) + 1) if p["id"] in order else 0
        players.append(item)

    return {
        "type": "state",
        "room": room["id"],
        "game": game,
        "game_revision": room.get("game_revision", 0),
        "players": players,
        "you": player_id,
        "host": room.get("host"),
        "started": room["started"],
        "finished": room["finished"],
        "ai_mode": bool(room.get("ai_mode")),
        "solo_ai_mode": bool(room.get("solo_ai_mode")),
        "min_players": 2 if game in ({"animal", "memory"} | MONOPOLY_GAMES) else 1,
        "max_players": room.get("max_players", MAX_PLAYERS),
        "is_public": bool(room.get("is_public", True)),
        "rematch_ready": list(room.get("rematch_ready", [])),
        "state": state,
    }


async def _send_serialized(ws, payload):
    if ws is None or ws.closed:
        return
    lock = WS_SEND_LOCKS.setdefault(id(ws), asyncio.Lock())
    try:
        async with lock:
            if ws is not None and not ws.closed:
                await ws.send_str(payload)
    except (ConnectionError, RuntimeError):
        pass
    finally:
        if ws is None or ws.closed:
            WS_SEND_LOCKS.pop(id(ws), None)


async def _send(ws, payload):
    if ws is None or ws.closed:
        return
    await _send_serialized(ws, json.dumps(payload, ensure_ascii=False))


async def _flush_send_queue(ws, ws_id):
    cancelled = False
    try:
        while ws is not None and not ws.closed:
            queue = WS_SEND_QUEUES.get(ws_id)
            if not queue:
                return
            _, message = queue.pop(0)
            await _send_serialized(ws, message)
    except asyncio.CancelledError:
        cancelled = True
        raise
    finally:
        if WS_SEND_TASKS.get(ws_id) is asyncio.current_task():
            WS_SEND_TASKS.pop(ws_id, None)
        if ws is None or ws.closed:
            WS_SEND_QUEUES.pop(ws_id, None)
        elif not cancelled and WS_SEND_QUEUES.get(ws_id):
            WS_SEND_TASKS[ws_id] = asyncio.create_task(_flush_send_queue(ws, ws_id))


def _schedule_send(ws, payload):
    if ws is None or ws.closed:
        return
    message = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    message_type = payload.get("type") if isinstance(payload, dict) else None
    ws_id = id(ws)
    queue = WS_SEND_QUEUES.setdefault(ws_id, [])
    item = (message_type, message)

    # A full state snapshot supersedes the previous unsent snapshot. Keep
    # drawing and other event messages in order, since those are not replaceable.
    if message_type == "state" and queue and queue[-1][0] == "state":
        queue[-1] = item
    else:
        queue.append(item)

    task = WS_SEND_TASKS.get(ws_id)
    if task is None or task.done():
        WS_SEND_TASKS[ws_id] = asyncio.create_task(_flush_send_queue(ws, ws_id))


def _cleanup_ws_send_state(ws):
    """Release per-connection send resources after its WebSocket handler exits."""
    if ws is None:
        return
    ws_id = id(ws)
    task = WS_SEND_TASKS.pop(ws_id, None)
    if task is not None and not task.done():
        task.cancel()
    WS_SEND_QUEUES.pop(ws_id, None)
    WS_SEND_LOCKS.pop(ws_id, None)


async def _broadcast(room, exclude_ws=None):
    # Build immutable snapshots now, but never wait for client network writes
    # while the caller may still hold the room lock.
    for player in tuple(room.get("players", [])):
        ws = player.get("ws")
        if ws is None or ws.closed or ws is exclude_ws:
            continue
        try:
            snapshot = _safe_state(room, player["id"])
            _schedule_send(ws, snapshot)
        except (KeyError, TypeError, ValueError):
            continue


def _start_territory(room):
    player_ids = [player["id"] for player in room["players"]]
    room["state"] = _create_territory_state(player_ids)
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []
    room["territory_next_step_at"] = _now()


def _ensure_territory_loop(room_id):
    task = TERRITORY_TASKS.get(room_id)
    if task is None or task.done():
        TERRITORY_TASKS[room_id] = asyncio.create_task(_territory_loop(room_id))


async def _territory_loop(room_id):
    try:
        while True:
            # Poll input twice as often as the movement cadence.
            await asyncio.sleep(0.05)
            room = ROOMS.get(room_id)
            lock = ROOM_LOCKS.get(room_id)
            if room is None or lock is None:
                return

            snapshots = []
            finished = False
            async with lock:
                if room.get("game") != "territory" or not room.get("started") or room.get("finished"):
                    return
                participants = room.get("players", [])
                if len(participants) not in (1, 2) or any(
                    player.get("ws") is None or player["ws"].closed
                    for player in participants
                ):
                    continue

                if _now() < float(room.get("territory_next_step_at", 0)):
                    continue
                outcome = _step_territory(room["state"])
                if not outcome.get("changed") and not outcome.get("finished"):
                    continue
                room["last_active"] = _now()
                # Keep the original 10-cell/s movement speed while checking
                # direction changes every 50 ms for faster steering.
                room["territory_next_step_at"] = _now() + 0.10
                if outcome.get("finished"):
                    winner_id = outcome.get("winner")
                    if winner_id:
                        winner = _player(room, winner_id)
                        winner_name = winner["name"] if winner else "Игрок"
                        _set_result(
                            room,
                            winner_id,
                            text=f"{winner_name} захватил арену и победил!",
                        )
                    else:
                        _set_result(
                            room,
                            draw=True,
                            text=("Оба игрока выбыли. Ничья!" if len(participants) > 1
                                  else "Тренировка завершена: ты выбыл."),
                        )
                # Serialize a consistent snapshot while holding the lock.
                # Network writes happen after releasing it so controls never wait
                # behind a slow participant's WebSocket.
                snapshots = [
                    (participant.get("ws"), _safe_state(room, participant["id"]))
                    for participant in list(room["players"])
                    if participant.get("ws") is not None and not participant["ws"].closed
                ]
                finished = bool(room.get("finished"))

            if snapshots:
                for ws, payload in snapshots:
                    _schedule_send(ws, payload)
            if finished:
                return
    except asyncio.CancelledError:
        raise
    finally:
        task = TERRITORY_TASKS.get(room_id)
        if task is asyncio.current_task():
            TERRITORY_TASKS.pop(room_id, None)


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


def _start_memory(room):
    players = room.get("players", [])
    if len(players) != 2 or any(player.get("bot") for player in players):
        raise ValueError("Для сетевой игры «Память» нужны два игрока.")
    icons = ["🐶", "🐱", "🦊", "🐼", "🐸", "🦁", "🐵", "🐧"]
    cards = icons * 2
    secrets.SystemRandom().shuffle(cards)
    first_id, second_id = players[0]["id"], players[1]["id"]
    room["state"] = {
        "phase": "play",
        "round_id": _new_id(12),
        "cards": cards,
        "opened": [],
        "matched": [],
        "turn": None,
        "scores": {first_id: 0, second_id: 0},
        "moves": 0,
        "last_message": "Оба игрока могут начать: первая карточка закрепит ход.",
    }
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []


async def _memory_hide_after_delay(room_id, round_id, player_id, opened_pair):
    await asyncio.sleep(0.85)
    room = ROOMS.get(room_id)
    lock = ROOM_LOCKS.get(room_id)
    if room is None or lock is None:
        return
    changed = False
    async with lock:
        if room.get("game") != "memory" or room.get("finished"):
            return
        state = room.get("state", {})
        if (
            state.get("round_id") != round_id
            or state.get("turn") != player_id
            or state.get("opened") != list(opened_pair)
            or len(opened_pair) != 2
        ):
            return
        cards = state.get("cards", [])
        if cards[opened_pair[0]] == cards[opened_pair[1]]:
            return
        state["opened"] = []
        player_ids = [player["id"] for player in room.get("players", [])]
        if len(player_ids) != 2 or player_id not in player_ids:
            return
        state["turn"] = player_ids[1] if player_ids[0] == player_id else player_ids[0]
        next_player = _player(room, state["turn"])
        state["last_message"] = (
            f"Пары не совпали. Теперь ходит {next_player['name']}."
            if next_player else "Пары не совпали. Ход переходит сопернику."
        )
        room["last_active"] = _now()
        changed = True
    if changed:
        await _broadcast(room)


def _set_result(room, winner_id=None, draw=False, text=None):
    room["finished"] = True
    room["rematch_ready"] = []
    room["state"]["result"] = {
        "winner": winner_id,
        "draw": bool(draw),
        "result_id": _new_id(12),
        "text": text or ("Ничья!" if draw else "Игра завершена"),
    }


def _start_pizdabol(room):
    player_ids = [player["id"] for player in room["players"]]
    room["state"] = _create_pizdabol_state(player_ids)
    # In solo mode, always let the human make the first move.
    if room.get("ai_mode") or room.get("solo_ai_mode"):
        human = next((player for player in room["players"] if not player.get("bot")), None)
        if human:
            human_id = human["id"]
            room["state"]["order"] = [human_id] + [
                pid for pid in room["state"]["order"] if pid != human_id
            ]
            room["state"]["turn"] = human_id
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []
    room["max_players"] = CARD_GAME_MAX_PLAYERS
    room["last_active"] = _now()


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


def _valid_battleship_ship(cells, expected_length):
    """Accept only an in-bounds, straight, contiguous ship of the requested length."""
    if not isinstance(cells, list) or len(cells) != expected_length:
        return False
    if any(type(cell) is not int or not 0 <= cell < 25 for cell in cells):
        return False
    if len(set(cells)) != expected_length:
        return False

    rows = {cell // 5 for cell in cells}
    cols = {cell % 5 for cell in cells}
    if len(rows) == 1:
        ordered = sorted(cell % 5 for cell in cells)
        return ordered == list(range(ordered[0], ordered[0] + expected_length))
    if len(cols) == 1:
        ordered = sorted(cell // 5 for cell in cells)
        return ordered == list(range(ordered[0], ordered[0] + expected_length))
    return False



def _start_classic(room):
    """Start a server-authoritative classic game for the current room members."""
    try:
        room["state"] = _create_classic_state(
            room["game"], [player["id"] for player in room["players"]]
        )
    except ValueError as error:
        return str(error)
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []
    return None


def _start_ludo(room):
    """Start a new match using the dedicated Ludo rules engine."""
    player_ids = [player["id"] for player in room["players"]]
    room["state"] = _create_ludo_state(player_ids)
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []



def _start_battleship(room):
    player_ids = [p["id"] for p in room["players"]]
    if len(player_ids) != 2:
        return
    room["state"] = {
        "phase": "placing",
        "placements": {pid: [] for pid in player_ids},
        "ready": {pid: False for pid in player_ids},
        "boards": {},
        "shots": [],
        "turn": None,
    }
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []



def _four_has_win(board, row, col, mark):
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        count = 1
        for sign in (-1, 1):
            r, c = row + dr * sign, col + dc * sign
            while 0 <= r < 6 and 0 <= c < 7 and board[r][c] == mark:
                count += 1
                r += dr * sign
                c += dc * sign
        if count >= 4:
            return True
    return False


def _ai_crocodile_drawing():
    """Return a small hand-built vector sketch and its answer for the AI drawer."""
    drawings = {
        "дом": [
            (0.20,0.42,0.50,0.16),(0.50,0.16,0.80,0.42),(0.25,0.40,0.25,0.82),
            (0.75,0.40,0.75,0.82),(0.25,0.82,0.75,0.82),(0.43,0.82,0.43,0.58),
            (0.43,0.58,0.57,0.58),(0.57,0.58,0.57,0.82),(0.32,0.49,0.41,0.49),
            (0.41,0.49,0.41,0.58),(0.41,0.58,0.32,0.58),(0.32,0.58,0.32,0.49),
        ],
        "рыба": [
            (0.20,0.50,0.42,0.30),(0.42,0.30,0.70,0.34),(0.70,0.34,0.82,0.50),
            (0.82,0.50,0.70,0.66),(0.70,0.66,0.42,0.70),(0.42,0.70,0.20,0.50),
            (0.20,0.50,0.08,0.35),(0.08,0.35,0.08,0.65),(0.08,0.65,0.20,0.50),
            (0.56,0.42,0.58,0.42),(0.58,0.42,0.58,0.44),
        ],
        "дерево": [
            (0.43,0.58,0.43,0.88),(0.57,0.58,0.57,0.88),(0.43,0.88,0.57,0.88),
            (0.50,0.12,0.24,0.50),(0.24,0.50,0.76,0.50),(0.76,0.50,0.50,0.12),
            (0.50,0.30,0.30,0.65),(0.30,0.65,0.70,0.65),(0.70,0.65,0.50,0.30),
        ],
        "машина": [
            (0.12,0.58,0.20,0.42),(0.20,0.42,0.67,0.42),(0.67,0.42,0.82,0.58),
            (0.12,0.58,0.12,0.72),(0.12,0.72,0.85,0.72),(0.85,0.72,0.85,0.58),
            (0.28,0.42,0.37,0.25),(0.37,0.25,0.62,0.25),(0.62,0.25,0.72,0.42),
            (0.28,0.72,0.28,0.78),(0.28,0.78,0.42,0.78),(0.42,0.78,0.42,0.72),
            (0.62,0.72,0.62,0.78),(0.62,0.78,0.76,0.78),(0.76,0.78,0.76,0.72),
        ],
        "солнце": [
            (0.40,0.22,0.60,0.22),(0.60,0.22,0.76,0.38),(0.76,0.38,0.76,0.58),
            (0.76,0.58,0.60,0.74),(0.60,0.74,0.40,0.74),(0.40,0.74,0.24,0.58),
            (0.24,0.58,0.24,0.38),(0.24,0.38,0.40,0.22),
            (0.50,0.05,0.50,0.14),(0.50,0.82,0.50,0.94),(0.08,0.48,0.18,0.48),
            (0.82,0.48,0.92,0.48),(0.19,0.18,0.27,0.26),(0.73,0.70,0.81,0.78),
            (0.19,0.78,0.27,0.70),(0.73,0.26,0.81,0.18),
        ],
        "кошка": [
            (0.28,0.40,0.25,0.16),(0.25,0.16,0.45,0.30),(0.45,0.30,0.55,0.30),
            (0.55,0.30,0.75,0.16),(0.75,0.16,0.72,0.40),(0.72,0.40,0.75,0.58),
            (0.75,0.58,0.65,0.78),(0.65,0.78,0.35,0.78),(0.35,0.78,0.25,0.58),
            (0.25,0.58,0.28,0.40),(0.40,0.48,0.42,0.48),(0.58,0.48,0.60,0.48),
            (0.46,0.58,0.54,0.58),(0.50,0.58,0.50,0.66),
            (0.32,0.60,0.12,0.56),(0.32,0.65,0.12,0.69),(0.68,0.60,0.88,0.56),(0.68,0.65,0.88,0.69),
        ],
    }
    word = secrets.choice(tuple(drawings))
    strokes = [
        {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "color": "#111111", "width": 0.006}
        for x1, y1, x2, y2 in drawings[word]
    ]
    return word, strokes


def _start_crocodile_round(room, round_number):
    players = room["players"]
    word = secrets.choice(CROCODILE_WORDS)
    strokes = []
    if room.get("ai_mode") or room.get("solo_ai_mode"):
        human = next((p for p in players if not p.get("bot")), players[0])
        bot = next((p for p in players if p.get("bot")), None)
        if bot and round_number % 2 == 1:
            drawer = bot["id"]
            word, strokes = _ai_crocodile_drawing()
        else:
            drawer = human["id"]
    else:
        drawer = players[(round_number - 1) % len(players)]["id"]
    state = room["state"]
    state.update({
        "phase": "drawing",
        "drawer": drawer,
        "word": word,
        "round": round_number,
        "strokes": strokes,
        "deadline": _now() + 60,
        "round_result": "",
        "last_guess": "",
        "ai_last_guess_strokes": 0,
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



def _skribbl_open_turn(room, round_number, turn_index):
    players = room["players"]
    state = room["state"]
    settings = state.get("settings", SKRIBBL_DEFAULT_SETTINGS)
    drawer = players[turn_index]
    custom_words = list(settings.get("custom_words", []))
    raw_pool = custom_words if settings.get("custom_only") else list(SKRIBBL_WORDS) + custom_words
    pool_by_key = {}
    for raw_word in raw_pool:
        if not isinstance(raw_word, str) or not raw_word.strip():
            continue
        word = raw_word.strip()
        key = _normalize_word(word)
        if key:
            pool_by_key.setdefault(key, word)
    pool = list(pool_by_key.values())
    if not pool and not settings.get("custom_only"):
        pool = list(SKRIBBL_WORDS)
    used = {_normalize_word(word) for word in state.get("used_words", [])}
    available_pool = [word for word in pool if _normalize_word(word) not in used]
    # Start a new cycle only when every available word has already been used.
    if not available_pool:
        state["used_words"] = []
        available_pool = pool
    if not available_pool:
        raise ValueError("Нет доступных слов для нового раунда.")
    count = min(int(settings.get("word_count", 3)), len(available_pool))
    choices = secrets.SystemRandom().sample(available_pool, count)
    state.update({
        "phase": "choosing", "round": round_number,
        "turn_index": turn_index, "drawer": drawer["id"],
        "word": "", "choices": choices, "strokes": [], "redo_strokes": [],
        "background": "#ffffff", "guessed": [],
        "revealed_positions": [], "started_at": None,
        "deadline": _now() + 15, "round_result": "",
        "last_turn_points": {},
    })
    room["started"] = True
    room["finished"] = False
    room["last_active"] = _now()


def _skribbl_begin_drawing(room, word):
    state = room["state"]
    settings = state.get("settings", SKRIBBL_DEFAULT_SETTINGS)
    clean_word = str(word).strip()
    word_key = _normalize_word(clean_word)
    used_words = state.setdefault("used_words", [])
    used_keys = {_normalize_word(item) for item in used_words}
    if word_key and word_key not in used_keys:
        used_words.append(clean_word)
    state.update({
        "phase": "drawing", "word": clean_word, "choices": [],
        "strokes": [], "redo_strokes": [], "background": "#ffffff",
        "guessed": [], "revealed_positions": [],
        "started_at": _now(),
        "deadline": _now() + int(settings.get("draw_time", 80)),
        "round_result": "",
    })
    room["last_active"] = _now()


def _skribbl_start_game(room):
    settings = dict(room.get("state", {}).get("settings", SKRIBBL_DEFAULT_SETTINGS))
    state = _initial_game_state("skribbl")
    state["settings"] = settings
    state["scores"] = {player["id"]: 0 for player in room["players"]}
    room["state"] = state
    room["max_players"] = int(settings.get("players", SKRIBBL_DEFAULT_SETTINGS["players"]))
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []
    _skribbl_open_turn(room, 1, 0)
    old_task = SKRIBBL_TASKS.pop(room["id"], None)
    if old_task is not None:
        old_task.cancel()
    SKRIBBL_TASKS[room["id"]] = asyncio.create_task(_skribbl_round_loop(room["id"]))


def _skribbl_advance_turn(room):
    state = room["state"]
    settings = state.get("settings", SKRIBBL_DEFAULT_SETTINGS)
    next_index = int(state.get("turn_index", -1)) + 1
    next_round = int(state.get("round", 1))
    if next_index >= len(room["players"]):
        next_round += 1
        next_index = 0
    if next_round > int(settings.get("rounds", 3)):
        scores = state.get("scores", {})
        high_score = max(scores.values(), default=0)
        winners = [pid for pid, score in scores.items() if score == high_score]
        names = [player["name"] for player in room["players"] if player["id"] in winners]
        if len(names) == 1:
            result_text = f"Победитель: {names[0]} · {high_score} очков!"
        elif names:
            result_text = f"Ничья между {', '.join(names)} · {high_score} очков!"
        else:
            result_text = "Игра завершена!"
        state["phase"] = "finished"
        state["deadline"] = None
        state["round_result"] = result_text
        state["result"] = {
            "result_id": _new_id(12), "text": result_text,
            "winners": winners, "draw": len(winners) != 1,
        }
        room["finished"] = True
        room["last_active"] = _now()
        return
    _skribbl_open_turn(room, next_round, next_index)


async def _skribbl_round_loop(room_id):
    try:
        while True:
            await asyncio.sleep(0.5)
            room = ROOMS.get(room_id)
            lock = ROOM_LOCKS.get(room_id)
            if room is None or lock is None:
                return
            changed = False
            finished = False
            async with lock:
                if room.get("game") not in SKRIBBL_GAMES or room.get("finished"):
                    return
                state = room["state"]
                now = _now()
                phase = state.get("phase")
                if phase == "choosing" and state.get("deadline") is not None and now >= state["deadline"]:
                    choices = state.get("choices", [])
                    if choices:
                        _skribbl_begin_drawing(room, secrets.choice(choices))
                        changed = True
                elif phase == "drawing":
                    settings = state.get("settings", SKRIBBL_DEFAULT_SETTINGS)
                    draw_time = max(1, int(settings.get("draw_time", 80)))
                    hints = max(0, min(5, int(settings.get("hints", 2))))
                    elapsed = max(0, now - float(state.get("started_at") or now))
                    target_hints = min(hints, int(elapsed / (draw_time / (hints + 1)))) if hints else 0
                    revealed = state.setdefault("revealed_positions", [])
                    while len(revealed) < target_hints:
                        available = [
                            index for index, char in enumerate(state.get("word", ""))
                            if char.isalpha() and index not in revealed
                        ]
                        if not available:
                            break
                        revealed.append(secrets.choice(available))
                        changed = True
                    if state.get("deadline") is not None and now >= state["deadline"]:
                        state["phase"] = "round_end"
                        state["round_result"] = "Время вышло!"
                        state["deadline"] = now + 5
                        changed = True
                elif phase == "round_end" and state.get("deadline") is not None and now >= state["deadline"]:
                    _skribbl_advance_turn(room)
                    changed = True
                    finished = bool(room.get("finished"))
                elif phase == "finished":
                    return
                if changed:
                    room["last_active"] = now
            if changed:
                await _broadcast(room)
            if finished:
                return
    except asyncio.CancelledError:
        raise
    finally:
        task = SKRIBBL_TASKS.get(room_id)
        if task is asyncio.current_task():
            SKRIBBL_TASKS.pop(room_id, None)


def _mafia_check_winner(room):
    state = room["state"]
    roles = state["roles"]
    alive = state["alive"]
    mafia_alive = sum(1 for pid, role in roles.items() if role == "mafia" and alive.get(pid))
    town_alive = sum(1 for pid, role in roles.items() if role != "mafia" and alive.get(pid))
    if mafia_alive == 0:
        room["finished"] = True
        state["phase"] = "end"
        winners = [pid for pid, role in roles.items() if role != "mafia"]
        state["result"] = {"result_id": _new_id(12), "text": "Мирные жители победили! Мафия разоблачена.", "winners": winners}
        return True
    if mafia_alive >= town_alive:
        room["finished"] = True
        state["phase"] = "end"
        winners = [pid for pid, role in roles.items() if role == "mafia"]
        state["result"] = {"result_id": _new_id(12), "text": "Мафия победила! Город оказался во власти мафии.", "winners": winners}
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


def _ai_random_fleet():
    occupied = set()
    fleet = []
    rng = secrets.SystemRandom()
    for length in (3, 2, 1):
        for _ in range(300):
            horizontal = rng.choice((True, False))
            if horizontal:
                row, col = rng.randrange(5), rng.randrange(6 - length)
                cells = [row * 5 + col + offset for offset in range(length)]
            else:
                row, col = rng.randrange(6 - length), rng.randrange(5)
                cells = [(row + offset) * 5 + col for offset in range(length)]
            if not occupied.intersection(cells):
                occupied.update(cells)
                fleet.append(cells)
                break
    return fleet


def _ai_ttt_move(board, difficulty="hard"):
    """Choose an optimal Tic Tac Toe move; difficulty is intentionally ignored."""
    if len(board) != 9:
        return None
    empty = [i for i, value in enumerate(board) if value is None]
    if not empty:
        return None

    # Perfect minimax: prefer faster wins, draws over losses, and delay
    # unavoidable losses for as long as possible.
    priority = (4, 0, 2, 6, 8, 1, 3, 5, 7)
    memo = {}

    def minimax(current, turn, depth):
        winner, _ = _winner_ttt(current)
        if winner == "O":
            return 10 - depth
        if winner == "X":
            return depth - 10
        if all(current):
            return 0

        key = (tuple(current), turn, depth)
        if key in memo:
            return memo[key]

        scores = []
        next_turn = "X" if turn == "O" else "O"
        for index in priority:
            if current[index] is not None:
                continue
            trial = list(current)
            trial[index] = turn
            scores.append(minimax(trial, next_turn, depth + 1))

        result = max(scores) if turn == "O" else min(scores)
        memo[key] = result
        return result

    best_moves = []
    best_score = -10_000
    for index in priority:
        if board[index] is not None:
            continue
        trial = list(board)
        trial[index] = "O"
        score = minimax(trial, "X", 1)
        if score > best_score:
            best_moves, best_score = [index], score
        elif score == best_score:
            best_moves.append(index)

    # Keep the strategy perfect, but avoid repeating the same equally strong
    # reply when this exact position appears in a later game.
    position = tuple(board)
    previous = _TTT_AI_LAST_MOVE_BY_POSITION.get(position)
    alternatives = [move for move in best_moves if move != previous]
    chosen = secrets.choice(alternatives or best_moves)
    if len(_TTT_AI_LAST_MOVE_BY_POSITION) >= 6000 and position not in _TTT_AI_LAST_MOVE_BY_POSITION:
        _TTT_AI_LAST_MOVE_BY_POSITION.pop(next(iter(_TTT_AI_LAST_MOVE_BY_POSITION)), None)
    _TTT_AI_LAST_MOVE_BY_POSITION[position] = chosen
    return chosen

def _ai_four_move(room, bot_id):
    board = room["state"]["board"]
    bot_mark = room["state"].get("marks", {}).get(bot_id, 1)
    human_mark = 0 if bot_mark == 1 else 1
    legal = [c for c in range(7) if board[0][c] is None]
    if not legal:
        return None
    if room.get("ai_difficulty") != "easy":
        for mark in (bot_mark, human_mark):
            for col in legal:
                row = next(r for r in range(5, -1, -1) if board[r][col] is None)
                trial = [line[:] for line in board]
                trial[row][col] = mark
                if _four_has_win(trial, row, col, mark):
                    return col
    if room.get("ai_difficulty") == "easy":
        return secrets.choice(legal)
    preferred = [c for c in (3, 2, 4, 1, 5, 0, 6) if c in legal]
    return preferred[0]



def _ai_finish_spy(room):
    state = room["state"]
    counts = {}
    for voted in state["votes"].values():
        counts[voted] = counts.get(voted, 0) + 1
    high = max(counts.values()) if counts else 0
    top = [pid for pid, count in counts.items() if count == high]
    suspected = top[0] if len(top) == 1 else None
    spy_id = next((pid for pid, role in state["roles"].items() if role == "spy"), None)
    state["phase"] = "end"
    room["finished"] = True
    winner_ids = [pid for pid, role in state["roles"].items() if role != "spy"] if suspected == spy_id else ([spy_id] if spy_id else [])
    state["result"] = {
        "result_id": _new_id(12),
        "text": "Команда победила! Шпиона вычислили." if suspected == spy_id
        else "Шпион победил! Голосование не раскрыло его.",
        "winners": winner_ids,
    }
    state["spy_id"] = spy_id


def _next_chess_ai_style():
    """Cycle through five distinct match styles before repeating one."""
    available = [
        style for style in CHESS_AI_STYLES
        if style not in CHESS_AI_RECENT_STYLES
    ]
    style = secrets.choice(available or CHESS_AI_STYLES)
    CHESS_AI_RECENT_STYLES.append(style)
    del CHESS_AI_RECENT_STYLES[:-len(CHESS_AI_STYLES)]
    return style


async def _run_chess_ai(room_id):
    """Calculate a chess reply off the event loop, then apply it safely."""
    try:
        lock = ROOM_LOCKS.get(room_id)
        room = ROOMS.get(room_id)
        if room is None or lock is None:
            return

        async with lock:
            room = ROOMS.get(room_id)
            if room is None or room.get("game") != "chess" or room.get("finished"):
                return
            bots = [p for p in room.get("players", []) if p.get("bot")]
            if not (room.get("ai_mode") or room.get("solo_ai_mode")) or not bots:
                return
            bot = next((p for p in bots if p["id"] == room["state"].get("turn")), None)
            if bot is None:
                return
            bot_id = bot["id"]
            position = copy.deepcopy(room["state"])
            # Change strategic profile on every AI reply, avoiding the last two.
            # The first reply also rotates between styles across fresh rooms.
            style_history = room.setdefault("chess_ai_style_history", [])
            if not style_history:
                style = _next_chess_ai_style()
            else:
                available_styles = [
                    candidate for candidate in CHESS_AI_STYLES
                    if candidate not in style_history[-2:]
                ]
                if not available_styles:
                    available_styles = [
                        candidate for candidate in CHESS_AI_STYLES
                        if candidate != style_history[-1]
                    ]
                style = secrets.choice(available_styles or CHESS_AI_STYLES)
            style_history.append(style)
            del style_history[:-2]
            position["_ai_style"] = style

        # Keep CPU-heavy search away from the aiohttp/WebSocket event loop.
        move = await asyncio.to_thread(_choose_chess_move, position, bot_id)
        if not move:
            return

        lock = ROOM_LOCKS.get(room_id)
        if lock is None:
            return
        async with lock:
            room = ROOMS.get(room_id)
            if (
                room is None
                or room.get("game") != "chess"
                or room.get("finished")
                or room["state"].get("turn") != bot_id
                or room["state"].get("board") != position.get("board")
                or room["state"].get("last_move") != position.get("last_move")
            ):
                return

            outcome = _handle_classic_action(
                "chess", room["state"], bot_id, "chess_move",
                {"from": move["from"], "to": move["to"], "promotion": "q"},
            )
            if outcome:
                if outcome.get("draw"):
                    _set_result(room, draw=True, text=outcome.get("text") or "Ничья!")
                elif outcome.get("winner"):
                    _set_result(room, outcome["winner"], text=outcome.get("text") or "Победил UGRAX ИИ!")
            room["last_active"] = _now()
            if room.get("finished"):
                result = room.get("state", {}).get("result")
                if isinstance(result, dict):
                    result.setdefault("result_id", secrets.token_hex(8))
            await _broadcast(room)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # Keep the room usable even if an unexpected AI-search error occurs.
        print(f"UGRAX chess AI error in room {room_id}: {exc}")
    finally:
        task = asyncio.current_task()
        if CHESS_AI_TASKS.get(room_id) is task:
            CHESS_AI_TASKS.pop(room_id, None)


def _queue_chess_ai(room_id):
    task = CHESS_AI_TASKS.get(room_id)
    if task is None or task.done():
        CHESS_AI_TASKS[room_id] = asyncio.create_task(_run_chess_ai(room_id))


def _advance_pizdabol_ai(room, bots, humans, difficulty):
    """Play Pizdabol turns through the regular server-authoritative rules engine."""
    state = room["state"]
    bot_ids = {player["id"] for player in bots}
    rng = secrets.SystemRandom()

    # Continue after a successful challenge if the bot wins the pile and keeps the turn.
    for _ in range(3):
        bot_id = state.get("turn")
        if bot_id not in bot_ids or room.get("finished"):
            break

        if state.get("phase") == "play":
            hand = list(state.get("hands", {}).get(bot_id, []))
            if not hand:
                break
            required_rank = state.get("required_rank", "2")
            matching = [
                card_id for card_id in hand
                if _PIZDABOL_CARD_BY_ID.get(card_id, {}).get("rank") == required_rank
            ]
            play_truthfully = bool(matching) and rng.randrange(100) < 84
            candidates = matching if play_truthfully else [
                card_id for card_id in hand if card_id not in matching
            ]
            if not candidates:
                candidates = hand

            count = 2 if len(candidates) > 1 and (
                len(hand) <= 4 or rng.randrange(100) < 25
            ) else 1
            card_ids = rng.sample(candidates, min(count, len(candidates)))
            outcome = _handle_pizdabol_action(
                state, bot_id, "pizdabol_play", {"card_ids": card_ids}
            )

        elif state.get("phase") == "challenge":
            last_play = state.get("last_play") or {}
            actor_id = last_play.get("player_id")
            played_ids = list(last_play.get("card_ids", []))
            if not actor_id or actor_id in bot_ids or not played_ids:
                break

            claimed_rank = last_play.get("claimed_rank")
            truthful = all(
                _PIZDABOL_CARD_BY_ID.get(card_id, {}).get("rank") == claimed_rank
                for card_id in played_ids
            )
            challenge_chance = {
                "easy": (43 if not truthful else 5),
                "medium": (72 if not truthful else 13),
                "hard": (90 if not truthful else 22),
            }.get(difficulty, 72 if not truthful else 13)
            if len(state.get("hands", {}).get(actor_id, [])) <= 2:
                challenge_chance = min(97, challenge_chance + 10)
            bot_action = (
                "pizdabol_challenge"
                if rng.randrange(100) < challenge_chance
                else "pizdabol_believe"
            )
            outcome = _handle_pizdabol_action(state, bot_id, bot_action, {})

        else:
            break

        if isinstance(outcome, str):
            break
        if isinstance(outcome, dict) and outcome.get("winner"):
            winner = _player(room, outcome["winner"])
            winner_name = winner.get("name", "Игрок") if winner else "Игрок"
            _set_result(
                room, outcome["winner"],
                text=f"{winner_name} победил! {outcome.get('text', '')}".strip(),
            )
            break

    room["last_active"] = _now()


def _advance_ai(room):
    """Apply one turn of each scripted computer opponent."""
    if not (room.get("ai_mode") or room.get("solo_ai_mode")) or room.get("finished"):
        return
    bots = [p for p in room["players"] if p.get("bot")]
    humans = [p for p in room["players"] if not p.get("bot")]
    if not bots or not humans:
        return
    game = room["game"]
    state = room["state"]
    bot_ids = {p["id"] for p in bots}
    human_ids = {p["id"] for p in humans}
    difficulty = room.get("ai_difficulty", "medium")

    if game == "chess" and state.get("turn") in bot_ids:
        # The WebSocket handler can broadcast the human move immediately;
        # the worker sends a second snapshot after the computer replies.
        _queue_chess_ai(room["id"])

    elif game == "ttt" and state.get("turn") == "O":
        index = _ai_ttt_move(state["board"], "hard")
        if index is not None:
            state["board"][index] = "O"
            winner, line = _winner_ttt(state["board"])
            if winner:
                state["winning_line"] = list(line)
                _set_result(room, bots[0]["id"], text="Победил UGRAX ИИ!")
            elif all(state["board"]):
                _set_result(room, draw=True, text="Ничья!")
            else:
                state["turn"] = "X"

    elif game == "rps":
        picks = state.setdefault("picks", {})
        if "1" not in picks:
            picks["1"] = secrets.choice(("rock", "paper", "scissors"))
        if len(picks) == 2:
            a, b = picks["0"], picks["1"]
            if a == b:
                _set_result(room, draw=True, text="Ничья!")
            elif (a, b) in (("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")):
                _set_result(room, humans[0]["id"], text=f"Победил {humans[0]['name']}!")
            else:
                _set_result(room, bots[0]["id"], text="Победил UGRAX ИИ!")

    elif game == "dice":
        rolls = state.setdefault("rolls", {})
        if "1" not in rolls:
            rolls["1"] = secrets.randbelow(12) + 1
        if len(rolls) == 2:
            a, b = rolls["0"], rolls["1"]
            if a == b:
                _set_result(room, draw=True, text="Выпало одинаковое число — ничья!")
            else:
                winner = humans[0] if a > b else bots[0]
                _set_result(room, winner["id"], text=f"Победил {winner['name']}!")

    elif game == "coin":
        picks = state.setdefault("picks", {})
        if "1" not in picks:
            picks["1"] = secrets.choice(("heads", "tails"))
        if len(picks) == 2 and "coin_result" not in state:
            outcome = secrets.choice(("heads", "tails"))
            state["coin_result"] = outcome
            winners = [i for i in range(2) if picks[str(i)] == outcome]
            if len(winners) == 2:
                _set_result(room, draw=True, text="Оба угадали!")
            elif len(winners) == 1:
                winner = room["players"][winners[0]]
                _set_result(room, winner["id"], text=f"Угадал {winner['name']}!")
            else:
                side = "Орёл" if outcome == "heads" else "Решка"
                _set_result(room, draw=True, text=f"Выпало {side} — никто не угадал.")

    elif game == "pizdabol":
        _advance_pizdabol_ai(room, bots, humans, difficulty)

    elif game == "animal":
        if state.get("phase") == "play":
            if not state.get("ai_remaining"):
                state["ai_remaining"] = list(range(len(state.get("animals", ANIMALS))))
            guess = state.get("ai_guess")
            answer = state.get("last_answer")
            if guess is not None and answer == "yes":
                _set_result(room, bots[0]["id"], text=f"UGRAX ИИ угадал животное: {state['animals'][guess]}!")
            else:
                if guess is not None and answer == "no":
                    state["ai_remaining"] = [i for i in state["ai_remaining"] if i != guess]
                    state["remaining"] = list(state["ai_remaining"])
                if not state.get("ai_remaining"):
                    _set_result(room, humans[0]["id"], text="Ты победил! ИИ перебрал все варианты.")
                else:
                    state["ai_guess"] = secrets.choice(state["ai_remaining"])
                    state["last_answer"] = None

    elif game == "four" and state.get("turn") in bot_ids:
        bot = next(p for p in bots if p["id"] == state["turn"])
        column = _ai_four_move(room, bot["id"])
        if column is not None:
            row = next(r for r in range(5, -1, -1) if state["board"][r][column] is None)
            mark = state.get("marks", {}).get(bot["id"], 1)
            state["board"][row][column] = mark
            state["moves"] = state.get("moves", 0) + 1
            if _four_has_win(state["board"], row, column, mark):
                _set_result(room, bot["id"], text="Победил UGRAX ИИ! Четыре фишки в ряд.")
            elif state["moves"] >= 42:
                _set_result(room, draw=True, text="Ничья! Поле заполнено.")
            else:
                state["turn"] = humans[0]["id"]

    elif game == "battleship":
        bot = bots[0]
        if state.get("phase") == "placing":
            placements = state.setdefault("placements", {})
            ready = state.setdefault("ready", {})
            if not ready.get(bot["id"]):
                placements[bot["id"]] = _ai_random_fleet()
                ready[bot["id"]] = True
            player_ids = [p["id"] for p in room["players"]]
            if all(ready.get(pid) for pid in player_ids):
                state["boards"] = {
                    pid: sorted(cell for ship in placements.get(pid, []) for cell in ship)
                    for pid in player_ids
                }
                state["phase"] = "battle"
                state["turn"] = humans[0]["id"]
        elif state.get("phase") == "battle" and state.get("turn") == bot["id"]:
            already = {shot["index"] for shot in state["shots"] if shot["by"] == bot["id"]}
            available = [cell for cell in range(25) if cell not in already]
            if available:
                if difficulty == "hard":
                    hit_cells = [shot["index"] for shot in state["shots"] if shot["by"] == bot["id"] and shot["hit"]]
                    nearby = []
                    for cell in hit_cells:
                        row, col = divmod(cell, 5)
                        for rr, cc in ((row-1,col),(row+1,col),(row,col-1),(row,col+1)):
                            idx = rr*5+cc
                            if 0 <= rr < 5 and 0 <= cc < 5 and idx in available:
                                nearby.append(idx)
                    if nearby:
                        available = list(set(nearby))
                target = humans[0]["id"]
                index = secrets.choice(available)
                hit = index in state["boards"][target]
                state["shots"].append({"by": bot["id"], "target": target, "index": index, "hit": hit})
                hit_count = sum(1 for shot in state["shots"] if shot["by"] == bot["id"] and shot["target"] == target and shot["hit"])
                if hit_count >= len(state["boards"][target]):
                    _set_result(room, bot["id"], text="Победил UGRAX ИИ! Все корабли найдены.")
                else:
                    state["turn"] = target

    elif game == "blackwhite" and state.get("phase") == "choose":
        for bot in bots:
            state.setdefault("picks", {}).setdefault(bot["id"], secrets.choice(("black", "white")))
        if len(state["picks"]) == len(room["players"]):
            wheel_position = secrets.choice((
                secrets.randbelow(157) + 12,
                secrets.randbelow(157) + 192,
            ))
            result = "black" if wheel_position < 180 else "white"
            spin_angle = (360 - wheel_position) % 360
            state["result_color"] = result
            state["spin_angle"] = spin_angle
            state["phase"] = "reveal"
            state["round_picks"] = dict(state["picks"])
            winner_ids = [pid for pid, pick in state["picks"].items() if pick == result]
            winners = [p["name"] for p in room["players"] if p["id"] in winner_ids]
            room["finished"] = True
            result_text = "Угадали: " + ", ".join(winners) if winners else "Никто не угадал цвет."
            state["result"] = {"result_id": _new_id(12), "text": result_text, "winners": winner_ids, "draw": False}
            for pid in winner_ids:
                state["scores"][pid] = state["scores"].get(pid, 0) + 1

    elif game == "mafia":
        if state.get("phase") == "night":
            roles, alive, actions = state["roles"], state["alive"], state["night_actions"]
            for bot in bots:
                bot_role = roles.get(bot["id"])
                if not bot_role or not alive.get(bot["id"]):
                    continue
                slot = bot_role if bot_role in {"mafia", "detective", "doctor"} else None
                if not slot or actions.get(slot) is not None:
                    continue
                candidates = [p["id"] for p in room["players"] if p["id"] != bot["id"] and alive.get(p["id"])]
                if bot_role == "mafia":
                    candidates = [pid for pid in candidates if roles.get(pid) != "mafia"]
                if candidates:
                    actions[slot] = secrets.choice(candidates)
            _mafia_maybe_resolve_night(room)

        if state.get("phase") == "day" and not room.get("finished"):
            for bot in bots:
                if not state["alive"].get(bot["id"]) or bot["id"] in state["votes"]:
                    continue
                candidates = [p["id"] for p in room["players"] if p["id"] != bot["id"] and state["alive"].get(p["id"])]
                if not candidates:
                    continue
                if state["roles"].get(bot["id"]) == "mafia":
                    targets = [pid for pid in candidates if state["roles"].get(pid) != "mafia"]
                    target = humans[0]["id"] if humans[0]["id"] in targets else secrets.choice(targets or candidates)
                else:
                    mafias = [pid for pid in candidates if state["roles"].get(pid) == "mafia"]
                    target = mafias[0] if mafias else secrets.choice(candidates)
                state["votes"][bot["id"]] = target
            living = [pid for pid, alive in state["alive"].items() if alive]
            if living and all(pid in state["votes"] for pid in living):
                _resolve_mafia_vote(room)

        if (room.get("ai_mode") or room.get("solo_ai_mode")) and not room.get("finished") and not any(state["alive"].get(pid) for pid in human_ids):
            room["finished"] = True
            state["phase"] = "end"
            state["result"] = {
                "result_id": _new_id(12),
                "text": "Ты выбыл из игры. Партия с компьютерными соперниками завершена.",
                "winners": [p["id"] for p in bots],
            }

    elif game == "spy" and state.get("phase") == "discussion":
        spy_id = next((pid for pid, role in state["roles"].items() if role == "spy"), None)
        for bot in bots:
            if bot["id"] in state["votes"]:
                continue
            candidates = [p["id"] for p in room["players"] if p["id"] != bot["id"]]
            if not candidates:
                continue
            if state["roles"].get(bot["id"]) == "spy":
                target = humans[0]["id"]
            elif spy_id and spy_id != bot["id"]:
                target = spy_id
            else:
                target = secrets.choice(candidates)
            state["votes"][bot["id"]] = target
        if len(state["votes"]) == len(room["players"]):
            _ai_finish_spy(room)

    elif game == "crocodile" and state.get("phase") == "drawing":
        if state.get("drawer") in human_ids and len(state.get("strokes", [])) >= 4:
            stroke_count = len(state["strokes"])
            last = state.get("ai_last_guess_strokes", 0)
            if stroke_count - last >= 2:
                state["ai_last_guess_strokes"] = stroke_count
                chance = {"easy": 15, "medium": 30, "hard": 50}.get(difficulty, 30)
                if stroke_count >= 12:
                    chance = min(75, chance + 15)
                if secrets.randbelow(100) < chance:
                    bot = secrets.choice(bots)
                    drawer_id = state["drawer"]
                    state["phase"] = "round_end"
                    state["deadline"] = None
                    state["scores"][bot["id"]] = state["scores"].get(bot["id"], 0) + 1
                    state["scores"][drawer_id] = state["scores"].get(drawer_id, 0) + 1
                    state["round_result"] = "UGRAX ИИ угадал рисунок! Очко рисующему."
                else:
                    state["last_guess"] = "UGRAX ИИ: пока не могу разобрать рисунок…"

    room["last_active"] = _now()


def _start_monopoly(room):
    if not 2 <= len(room["players"]) <= MONOPOLY_MAX_PLAYERS:
        return "Для Монополии нужно от 2 до 6 игроков."
    room["state"] = _create_monopoly_state(room["players"])
    room["started"] = True
    room["finished"] = False
    room["rematch_ready"] = []


async def _handle_create(ws, data, name):
    game = str(data.get("game", ""))
    allowed = TWO_PLAYER_GAMES | PARTY_GAMES | THREE_PLAYER_GAMES | LUDO_GAMES | CLASSIC_GAMES | MONOPOLY_GAMES | COLLAB_GAMES | LOBBY_GAMES | SKRIBBL_GAMES
    if game not in allowed:
        await _send(ws, {"type": "error", "message": "Неизвестная игра."})
        return None
    vs_ai = bool(data.get("vs_ai"))
    solo_mode = bool(data.get("solo")) and game == "blockblast"
    if vs_ai and game in ({"colorwheel", "ludo", "monopoly", "territory", "lobby", "skribbl", "strawberry"} | (CLASSIC_GAMES - {"chess"})):
        await _send(ws, {"type": "error", "message": "В этой игре доступен режим с друзьями, но не с ИИ."})
        return None

    client_id = str(data.get("client_id", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{16,80}", client_id):
        client_id = ""

    # Keep one unfinished room per browser profile, even across tabs.
    if client_id:
        for existing_room in tuple(ROOMS.values()):
            if (
                existing_room.get("owner_client_id") != client_id
                or existing_room.get("game") != game
                or bool(existing_room.get("solo_mode")) != solo_mode
                or existing_room.get("finished")
                or _now() - existing_room.get("last_active", existing_room.get("created", 0)) > ROOM_TTL
            ):
                continue
            owner_id = existing_room.get("owner_player_id")
            owner_lock = ROOM_LOCKS.get(existing_room.get("id"))
            if not owner_id or owner_lock is None:
                continue
            async with owner_lock:
                current_room = ROOMS.get(existing_room.get("id"))
                owner = _player(current_room, owner_id) if current_room else None
                if current_room is None or current_room.get("finished") or owner is None:
                    continue
                old_ws = owner.get("ws")
                owner["ws"] = ws
                current_room["last_active"] = _now()
                await _send(ws, {
                    "type": "joined", "room": current_room["id"],
                    "you": owner_id, "game": current_room["game"],
                })
                await _send(ws, _safe_state(current_room, owner_id))
                if old_ws is not None and old_ws is not ws and not old_ws.closed:
                    await old_ws.close()
                return current_room["id"], owner_id

    room = _new_room(game)
    if solo_mode:
        room["solo_mode"] = True
        room["max_players"] = 1
        room["is_public"] = False
    pid = _new_id(12)
    room["host"] = pid
    room["owner_client_id"] = client_id
    room["owner_player_id"] = pid
    room["players"].append({"id": pid, "name": name[:32] or "Игрок 1", "ws": ws, "bot": False})

    if solo_mode:
        error = _start_blockblast(room)
        if error:
            await _send(ws, {"type": "error", "message": error})
            return None
    elif vs_ai:
        room["ai_mode"] = True
        room["ai_difficulty"] = "hard" if game in {"ttt", "chess"} else str(data.get("ai_difficulty", "medium"))
        if room["ai_difficulty"] not in {"easy", "medium", "hard"}:
            room["ai_difficulty"] = "medium"

        if game == "animal":
            room["players"].append({"id": _new_id(12), "name": "UGRAX ИИ", "ws": None, "bot": True})
            room["state"] = _initial_game_state("animal")
            room["started"] = True
        else:
            bot_count = 3 if game == "mafia" else (2 if game == "spy" else 1)
            for index in range(bot_count):
                room["players"].append({
                    "id": _new_id(12),
                    "name": "UGRAX ИИ" if bot_count == 1 else f"UGRAX ИИ {index + 1}",
                    "ws": None,
                    "bot": True,
                })

            if game == "chess":
                error = _start_classic(room)
                if error:
                    await _send(ws, {"type": "error", "message": error})
                    return None
            elif game == "mafia":
                _start_mafia(room)
            elif game == "spy":
                _start_spy(room)
            elif game == "crocodile":
                room["state"] = _initial_game_state("crocodile")
                room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
                _start_crocodile_round(room, 1)
            elif game == "blackwhite":
                room["state"] = _initial_game_state("blackwhite")
                room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
                room["started"] = True
            elif game in CARD_GAMES:
                _start_pizdabol(room)
            elif game == "battleship":
                _start_battleship(room)
            elif game == "four":
                bot_id = room["players"][1]["id"]
                room["state"]["turn"] = pid
                room["state"]["marks"] = {pid: 0, bot_id: 1}
                room["started"] = True
            elif game == "canvas":
                room["started"] = True
                room["state"]["strokes"] = [
                    {"x1": 0.50, "y1": 0.15, "x2": 0.80, "y2": 0.80, "color": "#8d79ff", "width": 0.012},
                    {"x1": 0.80, "y1": 0.80, "x2": 0.20, "y2": 0.80, "color": "#8d79ff", "width": 0.012},
                    {"x1": 0.20, "y1": 0.80, "x2": 0.50, "y2": 0.15, "color": "#8d79ff", "width": 0.012},
                ]
            else:
                room["started"] = True

        _advance_ai(room)
    elif game in COLLAB_GAMES:
        room["started"] = True

    await _send(ws, {"type": "created", "room": room["id"], "you": pid, "game": game})
    await _send(ws, _safe_state(room, pid))
    await _broadcast(room, exclude_ws=ws)
    return room["id"], pid


async def _handle_join(ws, data, name):
    room_id = str(data.get("room", "")).strip().upper()
    room = ROOMS.get(room_id)
    lock = ROOM_LOCKS.get(room_id)
    if not room or not lock or _now() - room.get("last_active", room["created"]) > ROOM_TTL:
        await _send(ws, {"type": "error", "message": "Комната не найдена или срок её действия истёк. Попроси ведущего прислать актуальную ссылку."})
        return None

    async with lock:
        room = ROOMS.get(room_id)
        if not room or _now() - room.get("last_active", room["created"]) > ROOM_TTL:
            await _send(ws, {"type": "error", "message": "Комната уже закрыта или срок её действия истёк."})
            return None

        pid = str(data.get("pid", ""))
        existing = _player(room, pid) if pid else None
        client_id = str(data.get("client_id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{16,80}", client_id):
            client_id = ""
        if existing is None and client_id:
            existing = next(
                (participant for participant in room["players"]
                 if not participant.get("bot") and participant.get("client_id") == client_id),
                None,
            )
        if existing:
            pid = existing["id"]
            old_ws = existing.get("ws")
            existing["ws"] = ws
            room["last_active"] = _now()
            await _send(ws, {"type": "joined", "room": room_id, "you": pid, "game": room["game"]})
            await _send(ws, _safe_state(room, pid))
            await _broadcast(room, exclude_ws=ws)
            if old_ws is not None and old_ws is not ws and not old_ws.closed:
                await old_ws.close()
            return room_id, pid

        if room.get("ai_mode"):
            await _send(ws, {"type": "error", "message": "Это закрытая комната для игры с ИИ."})
            return None

        if room["game"] in (TWO_PLAYER_GAMES | PARTY_GAMES | THREE_PLAYER_GAMES | LUDO_GAMES | MONOPOLY_GAMES | SKRIBBL_GAMES) and room["started"]:
            await _send(ws, {"type": "error", "message": "Эта игра уже началась. Новые игроки могут войти до старта партии."})
            return None

        max_players = room.get("max_players", MAX_PLAYERS)
        if len(room["players"]) >= max_players:
            await _send(ws, {"type": "error", "message": f"Комната заполнена (максимум {max_players} игроков)."})
            return None

        pid = _new_id(12)
        room["players"].append({
            "id": pid,
            "name": name[:32] or f"Игрок {len(room['players']) + 1}",
            "ws": ws,
            "client_id": client_id,
        })
        room["last_active"] = _now()
        if room["game"] in TWO_PLAYER_GAMES and room["game"] != "animal" and (
            len(room["players"]) == (2 if room["game"] == "blockblast" else MAX_PLAYERS)
        ):
            if room["game"] == "blockblast":
                _start_blockblast(room)
            elif room["game"] in DUEL_GAMES:
                _start_classic(room)
            elif room["game"] == "territory":
                _start_territory(room)
                _ensure_territory_loop(room_id)
            elif room["game"] == "memory":
                _start_memory(room)
            elif room["game"] == "battleship":
                _start_battleship(room)
            elif room["game"] == "animal":
                # Randomly assign chooser and guesser; this is independent of room host.
                secrets.SystemRandom().shuffle(room["players"])
                room["started"] = True
            elif room["game"] == "four":
                room["state"]["turn"] = room["players"][0]["id"]
                room["state"]["marks"] = {
                    room["players"][0]["id"]: 0,
                    room["players"][1]["id"]: 1,
                }
                room["started"] = True
            else:
                room["started"] = True
        await _send(ws, {"type": "joined", "room": room_id, "you": pid, "game": room["game"]})
        await _send(ws, _safe_state(room, pid))
        await _broadcast(room, exclude_ws=ws)
        return room_id, pid


def _claim_host_if_disconnected(room, player_id):
    """Let an online participant take over only when the current host is offline."""
    if room.get("host") == player_id:
        return True
    host = _player(room, room.get("host"))
    host_ws = host.get("ws") if host else None
    if host_ws is not None and not host_ws.closed:
        return False
    room["host"] = player_id
    return True


async def _handle_room_action(room, player_id, action, data):
    player = _player(room, player_id)
    if not player:
        return "Ты не участвуешь в этой игре."

    if action == "switch_game":
        if not _claim_host_if_disconnected(room, player_id):
            return "Сменить игру может только ведущий комнаты. Текущий ведущий ещё в сети."
        return _switch_room_game(room, str(data.get("game", "")).strip())


    if room["game"] == "strawberry" and action in {"strawberry_place", "strawberry_eat"}:
        state = room["state"]
        if room.get("finished") or state.get("phase") == "finished":
            return "Партия уже завершена."
        player_ids = [p["id"] for p in room["players"] if not p.get("bot")]
        if len(player_ids) != 2:
            return "Для игры нужны ровно два игрока."
        opponent_id = next(pid for pid in player_ids if pid != player_id)
        if action == "strawberry_place":
            if state.get("phase") != "setup":
                return "Расстановка уже завершена."
            if player_id in state.setdefault("ready", []):
                return "Ты уже расставил заражённые ягоды."
            try:
                berries = sorted(set(int(x) for x in data.get("berries", [])))
            except (TypeError, ValueError):
                return "Выбери ровно три клетки."
            if len(berries) != 3 or any(x < 0 or x > 8 for x in berries):
                return "Нужно выбрать ровно три клетки из девяти."
            state.setdefault("poison", {})[player_id] = berries
            state["ready"].append(player_id)
            state.setdefault("poison_counts", {}).setdefault(player_id, 0)
            state.setdefault("poison_counts", {}).setdefault(opponent_id, 0)
            state.setdefault("eaten", {}).setdefault(player_id, [])
            state.setdefault("eaten", {}).setdefault(opponent_id, [])
            state.setdefault("revealed", {}).setdefault(player_id, {})
            state.setdefault("revealed", {}).setdefault(opponent_id, {})
            if len(state["ready"]) == 2:
                state["phase"] = "play"
                state["turn"] = player_ids[0]
                state["last_message"] = "Оба поля готовы. Первый ход!"
            else:
                state["last_message"] = "Твоё поле готово. Ждём соперника."
            room["last_active"] = _now()
            return None

        if state.get("phase") != "play":
            return "Сначала оба игрока должны расставить ягоды."
        if state.get("turn") != player_id:
            return "Сейчас ход соперника."
        try:
            index = int(data.get("index"))
        except (TypeError, ValueError):
            return "Не удалось определить ягоду."
        if not 0 <= index < 9:
            return "Такой ягоды нет."
        eaten = state.setdefault("eaten", {}).setdefault(opponent_id, [])
        if index in eaten:
            return "Эту ягоду уже съели."
        poisoned = index in state.get("poison", {}).get(opponent_id, [])
        eaten.append(index)
        state.setdefault("revealed", {}).setdefault(opponent_id, {})[str(index)] = bool(poisoned)
        counts = state.setdefault("poison_counts", {})
        counts.setdefault(player_id, 0)
        counts.setdefault(opponent_id, 0)

        # Once a player eats their third poisonous berry, the opponent gets
        # exactly one deciding pick: a normal berry wins for them; a poisonous
        # berry makes the result a draw.
        deciding_player = state.get("deciding_player")
        if deciding_player == player_id:
            if poisoned:
                counts[player_id] = int(counts.get(player_id, 0)) + 1
                _set_result(room, draw=True, text="Ничья! В решающем ходе соперник тоже выбрал ядовитую ягоду.")
            else:
                winner = _player(room, player_id)
                _set_result(room, player_id, text=f"{winner.get('name', 'Игрок')} выбрал обычную ягоду в решающем ходе и победил!")
            state["phase"] = "finished"
        elif poisoned:
            counts[player_id] = int(counts.get(player_id, 0)) + 1
            if counts[player_id] >= 3:
                state["deciding_player"] = opponent_id
                state["last_message"] = (
                    f"Третья ядовитая ягода! Теперь решающий ход {(_player(room, opponent_id) or {}).get('name', 'соперника')}: "
                    "обычная ягода принесёт победу, ядовитая — ничью."
                )
            else:
                state["last_message"] = f"Ядовитая ягода! Съедено ядовитых: {counts[player_id]} из 3."
            state["turn"] = opponent_id
        else:
            # Before the deciding turn, victory requires all six ordinary
            # berries on the opponent's field to have been eaten.
            poison_cells = set(state.get("poison", {}).get(opponent_id, []))
            ordinary_cells = set(range(9)) - poison_cells
            if ordinary_cells.issubset(set(eaten)):
                winner = _player(room, player_id)
                _set_result(room, player_id, text=f"{winner.get('name', 'Игрок')} съел все обычные ягоды и победил!")
                state["phase"] = "finished"
            else:
                state["last_message"] = "Обычная ягода! Ход переходит сопернику."
                state["turn"] = opponent_id
        room["last_active"] = _now()
        return None

    if room["game"] in CARD_GAMES and action.startswith("pizdabol_"):
        if not room.get("started") or room.get("finished"):
            return "Партия ещё не началась или уже завершена."
        outcome = _handle_pizdabol_action(room["state"], player_id, action, data)
        if isinstance(outcome, str):
            return outcome
        if isinstance(outcome, dict) and outcome.get("winner"):
            winner = _player(room, outcome["winner"])
            winner_name = winner.get("name", "Игрок") if winner else "Игрок"
            _set_result(room, outcome["winner"], text=f"{winner_name} победил! {outcome.get('text', '')}".strip())
        room["last_active"] = _now()
        return None

    if room["game"] in SKRIBBL_GAMES and action == "skribbl_settings":
        if room.get("host") != player_id:
            return "Настройки может менять только создатель комнаты."
        if room.get("started"):
            return "Настройки можно менять только до начала игры."
        raw_settings = data.get("settings") or {}
        try:
            player_limit = int(raw_settings.get("players", 8))
            rounds = int(raw_settings.get("rounds", 3))
            draw_time = int(raw_settings.get("draw_time", 80))
            word_count = int(raw_settings.get("word_count", 3))
            hints = int(raw_settings.get("hints", 2))
        except (TypeError, ValueError):
            return "Проверь числовые настройки комнаты."
        if not 2 <= player_limit <= 20:
            return "Количество игроков должно быть от 2 до 20."
        if len(room["players"]) > player_limit:
            return f"В комнате уже {len(room['players'])} игроков. Сначала нужно освободить места."
        if not 2 <= rounds <= 10:
            return "Количество раундов должно быть от 2 до 10."
        if draw_time not in {15, 20, 30, 40, 50, 60, 70, 80, 90, 100, 120, 150, 180, 210, 240}:
            return "Выбери время рисования от 15 до 240 секунд."
        if not 1 <= word_count <= 5 or not 0 <= hints <= 5:
            return "Проверь количество вариантов слова и подсказок."
        mode = str(raw_settings.get("mode", "normal"))
        if mode not in {"normal", "hidden"}:
            return "Неизвестный режим слов."
        raw_words = raw_settings.get("custom_words", "")
        if isinstance(raw_words, list):
            raw_words = ",".join(str(item) for item in raw_words)
        words = list(dict.fromkeys(
            word.strip()[:32] for word in str(raw_words).split(",")
            if word.strip() and len(word.strip()) <= 32
        ))
        custom_only = bool(raw_settings.get("custom_only"))
        if custom_only and len(words) < player_limit * rounds:
            return f"Для игры без повторов нужно минимум {player_limit * rounds} уникальных своих слов."
        room["state"]["settings"] = {
            "players": player_limit, "rounds": rounds, "draw_time": draw_time,
            "word_count": word_count, "hints": hints, "mode": mode,
            "custom_words": words[:100], "custom_only": custom_only,
        }
        room["max_players"] = player_limit
        room["last_active"] = _now()
        return None

    if room["game"] == "memory" and action == "memory_flip":
        state = room["state"]
        if not room.get("started") or room.get("finished"):
            return "Партия ещё не началась или уже завершена."
        if state.get("turn") is not None and state.get("turn") != player_id:
            return "Сейчас ход другого игрока."
        try:
            index = int(data.get("index"))
        except (TypeError, ValueError):
            return "Не удалось определить карточку."
        cards = state.get("cards", [])
        if not 0 <= index < len(cards):
            return "Такой карточки нет."
        opened = state.setdefault("opened", [])
        matched = state.setdefault("matched", [])
        if index in opened or index in matched:
            return "Эта карточка уже открыта."
        if len(opened) >= 2:
            return "Подожди, пока карточки закроются."
        if state.get("turn") is None:
            state["turn"] = player_id
        opened.append(index)
        room["last_active"] = _now()
        if len(opened) == 1:
            state["last_message"] = "Открой вторую карточку."
            return None

        first, second = opened
        state["moves"] = int(state.get("moves", 0)) + 1
        if cards[first] == cards[second]:
            matched.extend([first, second])
            state["opened"] = []
            scores = state.setdefault("scores", {})
            scores[player_id] = scores.get(player_id, 0) + 1
            state["last_message"] = "Пара найдена! У тебя ещё один ход."
            if len(matched) == len(cards):
                ordered = sorted(
                    room["players"],
                    key=lambda item: scores.get(item["id"], 0),
                    reverse=True,
                )
                first_score = scores.get(ordered[0]["id"], 0)
                second_score = scores.get(ordered[1]["id"], 0)
                if first_score == second_score:
                    _set_result(room, draw=True, text="Ничья! Оба нашли одинаковое количество пар.")
                else:
                    winner = ordered[0]
                    _set_result(
                        room, winner["id"],
                        text=f"{winner['name']} победил в игре «Память»!",
                    )
        else:
            round_id = state.get("round_id")
            asyncio.create_task(
                _memory_hide_after_delay(
                    room["id"], round_id, player_id, (first, second)
                )
            )
            state["last_message"] = "Пары не совпали. Карточки скоро закроются."
        return None

    if action == "rematch":
        if not room["finished"]:
            return "Сначала нужно закончить текущую партию."
        ready = room.setdefault("rematch_ready", [])
        if player_id not in ready:
            ready.append(player_id)
        required_players = [
            p for p in room["players"]
            if not (room.get("ai_mode") or room.get("solo_ai_mode")) or not p.get("bot")
        ]
        if all(p["id"] in ready for p in required_players):
            room["rematch_ready"] = []
            if room["game"] == "blockblast":
                _start_blockblast(room)
            elif room["game"] == "memory":
                _start_memory(room)
            elif room["game"] == "mafia":
                _start_mafia(room)
            elif room["game"] == "spy":
                _start_spy(room)
            elif room["game"] == "battleship":
                _start_battleship(room)
            elif room["game"] == "colorwheel":
                room["state"] = _initial_game_state("colorwheel")
                room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
                room["finished"] = False
                room["started"] = True
            elif room["game"] == "blackwhite":
                room["state"] = _initial_game_state("blackwhite")
                room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
                room["finished"] = False
                room["started"] = True
            elif room["game"] in MONOPOLY_GAMES:
                _start_monopoly(room)
            elif room["game"] in CLASSIC_GAMES:
                if room["game"] == "chess" and (room.get("ai_mode") or room.get("solo_ai_mode")):
                    room.pop("chess_ai_style", None)
                    room["chess_ai_style_history"] = []
                _start_classic(room)
            elif room["game"] == "ludo":
                _start_ludo(room)
            elif room["game"] == "territory":
                _start_territory(room)
                _ensure_territory_loop(room["id"])
            elif room["game"] == "crocodile":
                room["state"] = _initial_game_state("crocodile")
                room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
                _start_crocodile_round(room, 1)
            elif room["game"] in CARD_GAMES:
                _start_pizdabol(room)
            elif room["game"] in SKRIBBL_GAMES:
                _skribbl_start_game(room)
            elif (room.get("ai_mode") or room.get("solo_ai_mode")) and room["game"] == "animal":
                # Keep the existing human-vs-AI roles; the AI guesses and the human answers.
                room["state"] = _initial_game_state("animal")
                room["finished"] = False
                room["started"] = True
            elif room["game"] == "animal":
                # Re-roll chooser/guesser on every online rematch, not by host status.
                secrets.SystemRandom().shuffle(room["players"])
                room["state"] = _initial_game_state("animal")
                room["finished"] = False
                room["started"] = True
            else:
                room["state"] = _initial_game_state(room["game"])
                room["finished"] = False
                room["started"] = True
                if room["game"] == "four" and any(p.get("bot") for p in room["players"]):
                    human_id = next(p["id"] for p in room["players"] if not p.get("bot"))
                    bot_id = next(p["id"] for p in room["players"] if p.get("bot"))
                    room["state"]["turn"] = human_id
                    room["state"]["marks"] = {human_id: 0, bot_id: 1}
                elif room["game"] == "four":
                    first_id, second_id = (p["id"] for p in room["players"][:2])
                    room["state"]["turn"] = first_id
                    room["state"]["marks"] = {first_id: 0, second_id: 1}
            if room.get("ai_mode") or room.get("solo_ai_mode"):
                _advance_ai(room)
        room["last_active"] = _now()
        return None

    if room["game"] in (TWO_PLAYER_GAMES | PARTY_GAMES | THREE_PLAYER_GAMES | LUDO_GAMES | CLASSIC_GAMES | MONOPOLY_GAMES | SKRIBBL_GAMES) and action == "start_party":
        if room["game"] not in {"dominoes", "dots", "pizdabol"} and not _claim_host_if_disconnected(room, player_id):
            return "Начать игру может только ведущий комнаты. Текущий ведущий ещё в сети."
        if room["started"]:
            return "Эта игра уже началась."
        humans = [p for p in room["players"] if not p.get("bot")]
        if room["game"] == "blockblast" and len(humans) != 2:
            return "Для Block Blast нужны ровно 2 игрока. Сейчас в комнате: " + str(len(humans)) + "."
        if room["game"] == "memory" and len(humans) < 2:
            return "Для игры «Память» нужен второй игрок. Пригласи друга по ссылке."
        if room["game"] == "animal" and len(humans) < 2:
            return "Для «Угадай животного» нужен второй игрок. Дождись, пока друг появится в лобби."
        if room["game"] in CARD_GAMES and not 1 <= len(humans) <= CARD_GAME_MAX_PLAYERS:
            return "Для «Пиздабола» можно играть одному с ИИ или с 2–6 участниками."
        if room["game"] in (CLASSIC_GAMES | LUDO_GAMES) and len(humans) < 2:
            return "Для этой игры нужно минимум 2 игрока. Пригласи друга по ссылке."
        if room["game"] in MONOPOLY_GAMES and len(humans) < 2:
            return "Для «Монополии» нужно минимум 2 игрока. Пригласи друга по ссылке."
        solo_bot_counts = {
            "ttt": 1, "rps": 1, "dice": 1, "coin": 1,
            "mafia": 3, "crocodile": 1, "spy": 2, "four": 1,
            "battleship": 1, "blackwhite": 1, "pizdabol": 1,
        }
        bot_count = solo_bot_counts.get(room["game"], 0)
        if len(humans) == 1 and bot_count and not room.get("ai_mode"):
            room["solo_ai_mode"] = True
            room["ai_difficulty"] = "hard" if room["game"] == "ttt" else "medium"
            for index in range(bot_count):
                bot_name = "UGRAX ИИ" if bot_count == 1 else f"UGRAX ИИ {index + 1}"
                room["players"].append({
                    "id": _new_id(12), "name": bot_name, "ws": None, "bot": True,
                })

        if room["game"] == "mafia" and len(room["players"]) < 4:
            return "Для «Мафии» нужно минимум 4 игрока. Пригласи ещё друзей или начни игру с ИИ."
        if room["game"] == "colorwheel" and len(humans) < 2:
            return "Для «Барабана» нужно минимум 2 игрока. Пригласи друга по ссылке."

        game = room["game"]
        if game == "blockblast":
            _start_blockblast(room)
        elif game == "mafia":
            _start_mafia(room)
        elif game == "spy":
            _start_spy(room)
        elif game == "crocodile":
            room["state"] = _initial_game_state("crocodile")
            room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
            _start_crocodile_round(room, 1)
        elif game == "colorwheel":
            room["state"] = _initial_game_state("colorwheel")
            room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
            room["started"] = True
            room["finished"] = False
        elif game == "blackwhite":
            room["state"] = _initial_game_state("blackwhite")
            room["state"]["scores"] = {p["id"]: 0 for p in room["players"]}
            room["started"] = True
            room["finished"] = False
        elif game in MONOPOLY_GAMES:
            error = _start_monopoly(room)
            if error:
                return error
        elif game in CLASSIC_GAMES:
            error = _start_classic(room)
            if error:
                return error
        elif game == "ludo":
            _start_ludo(room)
        elif game == "memory":
            _start_memory(room)
        elif game == "territory":
            _start_territory(room)
            _ensure_territory_loop(room["id"])
        elif game in SKRIBBL_GAMES:
            _skribbl_start_game(room)
        elif game in CARD_GAMES:
            _start_pizdabol(room)
        elif game == "battleship":
            _start_battleship(room)
        else:
            room["state"] = _initial_game_state(game)
            room["started"] = True
            room["finished"] = False
            if game == "animal":
                secrets.SystemRandom().shuffle(room["players"])
            if game == "four":
                human_id = next((p["id"] for p in room["players"] if not p.get("bot")), room["players"][0]["id"])
                opponent = next((p["id"] for p in room["players"] if p.get("id") != human_id), None)
                if opponent:
                    room["state"]["turn"] = human_id
                    room["state"]["marks"] = {human_id: 0, opponent: 1}
        _advance_ai(room)
        room["last_active"] = _now()
        return None

    if room["game"] == "canvas" or room["game"] in SKRIBBL_GAMES:
        state = room["state"]
        if room["game"] in SKRIBBL_GAMES and action in {
            "draw_line", "draw_lines", "clear_canvas", "canvas_undo",
            "skribbl_undo", "skribbl_redo", "skribbl_background", "skribbl_fill"
        }:
            if state.get("phase") != "drawing":
                return "Сейчас рисовать нельзя."
            if state.get("drawer") != player_id:
                return "Рисует только выбранный игрок."
        if room["game"] in SKRIBBL_GAMES and action == "skribbl_fill":
            raw_fill = data.get("fill") or {}
            if not isinstance(raw_fill, dict):
                return "Некорректная заливка."
            try:
                x = float(raw_fill.get("x"))
                y = float(raw_fill.get("y"))
            except (TypeError, ValueError):
                return "Не удалось определить точку заливки."
            if not 0 <= x <= 1 or not 0 <= y <= 1:
                return "Точка заливки находится за пределами холста."
            color = str(raw_fill.get("color", "#111111"))
            valid_hex = (
                len(color) == 7 and color.startswith("#")
                and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])
            )
            if not valid_hex:
                return "Некорректный цвет заливки."
            strokes = state.setdefault("strokes", [])
            if len(strokes) >= 5000:
                return "На холсте слишком много действий. Очистите его и продолжайте."
            fill = {
                "type": "fill", "x": x, "y": y,
                "color": color.lower(),
                "group": str(raw_fill.get("group", ""))[:48],
            }
            strokes.append(fill)
            state["redo_strokes"] = []
            room["last_active"] = _now()
            return {"draw_fill": fill}

        if action == "skribbl_background":
            color = str(data.get("color", "#ffffff"))
            valid_hex = (
                len(color) == 7 and color.startswith("#")
                and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])
            )
            if not valid_hex:
                return "Некорректный цвет фона."
            state["background"] = color.lower()
            room["last_active"] = _now()
            return {"canvas_background": state["background"]}
        if action in {"draw_line", "draw_lines"}:
            raw_lines = data.get("lines") if action == "draw_lines" else [data.get("line") or {}]
            if not isinstance(raw_lines, list) or not raw_lines or len(raw_lines) > 48:
                return "Некорректный пакет линий."
            strokes = state.setdefault("strokes", [])
            if len(strokes) + len(raw_lines) > 5000:
                return "На холсте слишком много линий. Очистите его и продолжайте."
            lines = []
            for raw in raw_lines:
                if not isinstance(raw, dict):
                    return "Не удалось прочитать линию рисунка."
                try:
                    line = {
                        "x1": max(0.0, min(1.0, float(raw.get("x1")))),
                        "y1": max(0.0, min(1.0, float(raw.get("y1")))),
                        "x2": max(0.0, min(1.0, float(raw.get("x2")))),
                        "y2": max(0.0, min(1.0, float(raw.get("y2")))),
                        "color": str(raw.get("color", "#111111")),
                        "width": max(0.001, min(0.05, float(raw.get("width", 0.007)))),
                        "opacity": max(0.08, min(1.0, float(raw.get("opacity", 1.0)))),
                        "erase": bool(raw.get("erase", False)),
                        "group": str(raw.get("group", ""))[:48],
                    }
                except (TypeError, ValueError):
                    return "Не удалось прочитать линию рисунка."
                color_value = line["color"]
                valid_hex = (
                    isinstance(color_value, str)
                    and len(color_value) == 7
                    and color_value.startswith("#")
                    and all(ch in "0123456789abcdefABCDEF" for ch in color_value[1:])
                )
                if not valid_hex:
                    line["color"] = "#111111"
                lines.append(line)
            strokes.extend(lines)
            if room["game"] in SKRIBBL_GAMES:
                state["redo_strokes"] = []
            room["last_active"] = _now()
            return {"draw_lines": lines} if action == "draw_lines" else {"draw_line": lines[0]}
        if action == "clear_canvas":
            if room["game"] in SKRIBBL_GAMES and state.get("drawer") != player_id:
                return "Очистить холст может только рисующий игрок."
            state["strokes"] = []
            if room["game"] in SKRIBBL_GAMES:
                state["redo_strokes"] = []
            room["last_active"] = _now()
            return {"clear_canvas": True}
        if action in {"canvas_undo", "skribbl_undo"}:
            strokes = state.setdefault("strokes", [])
            if room["game"] in SKRIBBL_GAMES and state.get("drawer") != player_id:
                return "Отменять штрихи может только рисующий игрок."
            if not strokes:
                return "На холсте пока нечего отменять."
            if room["game"] in SKRIBBL_GAMES:
                last_group = strokes[-1].get("group", "")
                start_index = len(strokes) - 1
                if last_group:
                    while start_index > 0 and strokes[start_index - 1].get("group", "") == last_group:
                        start_index -= 1
                removed = strokes[start_index:]
                state["strokes"] = strokes[:start_index]
                state.setdefault("redo_strokes", []).append(removed)
                state["redo_strokes"] = state["redo_strokes"][-80:]
            else:
                last_group = strokes[-1].get("group", "")
                if last_group:
                    state["strokes"] = [stroke for stroke in strokes if stroke.get("group", "") != last_group]
                else:
                    strokes.pop()
            room["last_active"] = _now()
            return None
        if action == "skribbl_redo":
            if room["game"] not in SKRIBBL_GAMES or state.get("drawer") != player_id:
                return "Повторить штрих может только рисующий игрок."
            strokes = state.setdefault("strokes", [])
            redo = state.setdefault("redo_strokes", [])
            if not redo:
                return "Пока нечего повторять."
            restored = redo.pop()
            if len(strokes) + len(restored) > 5000:
                return "На холсте слишком много линий."
            strokes.extend(restored)
            room["last_active"] = _now()
            return None

    if room["finished"]:
        return "Эта игра уже завершена. Нажмите «Играть снова», чтобы начать новый раунд."
    if not room["started"]:
        return "Ожидаем, пока ведущий начнёт игру."

    players = room["players"]
    state = room["state"]
    role = next(i for i, p in enumerate(players) if p["id"] == player_id)


    if room["game"] == "blockblast" and action == "blockblast_drag":
        state = room["state"]
        if not state.get("shared_board"):
            return "Совместное перетаскивание доступно в игре с другом."
        phase = str(data.get("phase", ""))
        active_drags = state.setdefault("active_drags", {})
        if phase == "start":
            try:
                slot = int(data.get("slot"))
            except (TypeError, ValueError):
                return "Не удалось определить фигурку."
            used = state.setdefault("used", {}).setdefault(player_id, [])
            if slot < 0 or slot >= len(state.get("pieces", [])) or slot in used:
                return "Эта фигурка уже недоступна."
            active = active_drags.get(str(slot))
            if active and active.get("player_id") != player_id:
                return "Друг уже держит эту фигурку."
            active_drags[str(slot)] = {"player_id": player_id, "slot": slot, "row": None, "col": None, "valid": False}
        elif phase == "move":
            try:
                slot = int(data.get("slot"))
            except (TypeError, ValueError):
                return "Не удалось определить фигурку."
            active = active_drags.get(str(slot))
            if not active or active.get("player_id") != player_id:
                return "Ты больше не держишь эту фигурку."
            try:
                row, col = int(data.get("row")), int(data.get("col"))
            except (TypeError, ValueError):
                active.update({"row": None, "col": None, "valid": False})
            else:
                if not (0 <= row < 8 and 0 <= col < 8):
                    return "Некорректная позиция фигурки."
                shape_id = state["pieces"][slot]
                shape = BLOCKBLAST_SHAPES[shape_id]
                board = state["boards"][next(iter(state["boards"]))]
                active.update({"row": row, "col": col, "valid": _blockblast_can_place(board, shape, row, col)})
        elif phase == "cancel":
            try:
                slot = int(data.get("slot"))
            except (TypeError, ValueError):
                return "Не удалось определить фигурку."
            active = active_drags.get(str(slot))
            if active and active.get("player_id") == player_id:
                active_drags.pop(str(slot), None)
            elif active:
                return "Эту фигурку держит другой игрок."
        else:
            return "Неизвестное состояние перетаскивания."
        room["last_active"] = _now()
        return {"blockblast_drag": True}

    if room["game"] == "blockblast" and action == "blockblast_place":
        state = room["state"]
        if player_id in state.get("finished_players", []):
            return "Твоя партия уже завершена. Дождись результата."
        try:
            slot = int(data.get("slot"))
            row = int(data.get("row"))
            col = int(data.get("col"))
        except (TypeError, ValueError):
            return "Не удалось определить фигуру или клетку."
        pieces = state.setdefault("pieces_by_player", {}).get(player_id, state.get("pieces", []))
        used = state.setdefault("used", {}).setdefault(player_id, [])
        if not 0 <= slot < len(pieces):
            return "Эта фигура недоступна."
        if slot in used:
            return "Эта фигура уже использована."
        active = state.setdefault("active_drags", {}).get(str(slot))
        if state.get("shared_board"):
            if active and active.get("player_id") != player_id:
                return "Эту фигурку сейчас держит друг."
        if not (0 <= row < 8 and 0 <= col < 8):
            return "Выбери клетку на поле."
        shape = BLOCKBLAST_SHAPES[pieces[slot]]
        if not _blockblast_can_place(state["boards"][player_id], shape, row, col):
            return "Фигура не помещается в этом месте."
        board = state["boards"][player_id]
        placed_cells = []
        for dr, dc in shape:
            cell_index = (row + dr) * 8 + col + dc
            board[cell_index] = 1
            placed_cells.append(cell_index)
        used.append(slot)
        if state.get("shared_board"):
            for pid in [p["id"] for p in room["players"] if not p.get("bot")]:
                state.setdefault("used", {})[pid] = used
            state.setdefault("active_drags", {}).pop(str(slot), None)

        full_rows = [r for r in range(8) if all(board[r * 8 + c] for c in range(8))]
        full_cols = [c for c in range(8) if all(board[r * 8 + c] for r in range(8))]
        cleared = set()
        for r in full_rows:
            cleared.update(r * 8 + c for c in range(8))
        for c in full_cols:
            cleared.update(r * 8 + c for r in range(8))
        for index in cleared:
            board[index] = 0
        state["scores"][player_id] = state["scores"].get(player_id, 0) + len(shape) * 10 + (len(full_rows) + len(full_cols)) * 100

        remaining_slots = [index for index in range(len(pieces)) if index not in used]
        if remaining_slots and not _blockblast_has_move(board, pieces, used):
            if state.get("shared_board"):
                active_ids = [p["id"] for p in room["players"] if not p.get("bot")]
                state["finished_players"] = list(active_ids)
            else:
                state.setdefault("finished_players", []).append(player_id)
            used[:] = list(range(len(pieces)))
        state["last_move_id"] = int(state.get("last_move_id", 0)) + 1
        state["last_move"] = {
            "player_id": player_id, "move_id": state["last_move_id"],
            "placed_cells": placed_cells,
            "cleared_rows": len(full_rows), "cleared_cols": len(full_cols),
        }
        _blockblast_advance(room, player_id)
        room["last_active"] = _now()
        return None

    if room["game"] in MONOPOLY_GAMES:
        outcome = _handle_monopoly_action(state, player_id, action, data)
        if isinstance(outcome, str):
            return outcome
        if isinstance(outcome, dict) and outcome.get("result"):
            result = outcome["result"]
            if result.get("winner"):
                _set_result(room, result["winner"], text=result.get("text", "Партия завершена."))
            else:
                _set_result(room, draw=True, text=result.get("text", "Партия завершена."))
        room["last_active"] = _now()
        return None

    if room["game"] in SKRIBBL_GAMES:
        if action == "skribbl_choose":
            if state.get("phase") != "choosing" or state.get("drawer") != player_id:
                return "Сейчас выбирать слово нельзя."
            choices = state.get("choices", [])
            try:
                choice_index = int(data.get("index"))
            except (TypeError, ValueError):
                return "Выбери один из предложенных вариантов."
            if not 0 <= choice_index < len(choices):
                return "Этот вариант слова недоступен."
            _skribbl_begin_drawing(room, choices[choice_index])
            room["last_active"] = _now()
            return None

        if action == "skribbl_chat":
            if state.get("phase") != "drawing":
                return "Сейчас чат для ответов закрыт."
            message = str(data.get("message", "")).strip()
            # Keep the game chat text-only: strip emoji and decorative pictographs.
            message = re.sub(r"[\U0001F000-\U0001FAFF\U0001FC00-\U0001FFFF\u2600-\u27BF\uFE0F\u200D]", "", message).strip()[:80]
            if not message:
                return "Напиши текст без эмодзи."
            if player_id != state.get("drawer") and player_id in state.get("guessed", []):
                return "Ты уже угадал слово. Дождись следующего хода."
            if player_id != state.get("drawer") and _normalize_word(message) == _normalize_word(state.get("word", "")):
                guessed = state.setdefault("guessed", [])
                if player_id in guessed:
                    return "Ты уже угадал слово."
                guessed.append(player_id)
                settings = state.get("settings", SKRIBBL_DEFAULT_SETTINGS)
                duration = max(1, int(settings.get("draw_time", 80)))
                remaining = max(0, float(state.get("deadline") or _now()) - _now())
                points = max(100, min(1000, int((1000 * remaining / duration) / 10) * 10))
                scores = state.setdefault("scores", {})
                scores[player_id] = scores.get(player_id, 0) + points
                drawer_id = state.get("drawer")
                scores[drawer_id] = scores.get(drawer_id, 0) + 100
                state.setdefault("chat", []).append({
                    "name": player["name"], "text": f"угадал слово · +{points}",
                    "kind": "correct", "time": int(_now()),
                })
                state.setdefault("last_turn_points", {})[player_id] = points
                guessers = [p for p in room["players"] if p["id"] != drawer_id]
                # The first correct guess ends this drawing turn; do not wait for everyone.
                if guessers and guessed:
                    state["phase"] = "round_end"
                    state["round_result"] = f"{player['name']} первым угадал слово!"
                    state["deadline"] = _now() + 3
            else:
                state.setdefault("chat", []).append({
                    "name": player["name"], "text": message,
                    "kind": "message", "time": int(_now()),
                })
            state["chat"] = state["chat"][-50:]
            room["last_active"] = _now()
            return None

    if room["game"] == "territory":
        if action != "territory_turn":
            return "Неизвестное действие."
        try:
            dx = int(data.get("dx"))
            dy = int(data.get("dy"))
            direction_changed = _set_territory_direction(state, player_id, dx, dy)
        except (TypeError, ValueError, TerritoryRuleError) as error:
            return str(error) or "Некорректное направление."
        room["last_active"] = _now()
        if direction_changed:
            # Apply a turn on the next 50 ms poll instead of waiting for the
            # previous movement interval to finish.
            room["territory_next_step_at"] = _now()
        return {"territory_direction": True}

    if room["game"] == "ludo":
        try:
            if action == "ludo_roll":
                _ludo_roll_dice(state, player_id)
                room["last_active"] = _now()
                return None

            if action == "ludo_move":
                try:
                    token_index = int(data.get("token"))
                except (TypeError, ValueError):
                    return "Не удалось определить фишку."

                outcome = _ludo_move_token(state, player_id, token_index)
                if outcome["won"]:
                    winner_name = next(
                        (player["name"] for player in players if player["id"] == player_id),
                        "Игрок",
                    )
                    _set_result(
                        room,
                        player_id,
                        text=f"{winner_name} привёл все 4 фишки к финишу и победил!",
                    )
                room["last_active"] = _now()
                return None

        except LudoRuleError as error:
            return str(error)


    if room["game"] in CLASSIC_GAMES:
        try:
            outcome = _handle_classic_action(room["game"], state, player_id, action, data)
        except (ValueError, TypeError, KeyError) as error:
            return str(error) or "Не удалось выполнить ход."
        if outcome:
            if outcome.get("draw"):
                _set_result(room, draw=True, text=outcome.get("text") or "Ничья!")
            else:
                winner_id = outcome.get("winner")
                winner = _player(room, winner_id) if winner_id else None
                if winner_id:
                    _set_result(room, winner_id, text=outcome.get("text") or f"Победил {winner['name'] if winner else 'игрок'}!")
        room["last_active"] = _now()
        return None

    if room["game"] == "four" and action == "four_drop":
        if state.get("turn") != player_id:
            return "Сейчас ход другого игрока."
        try:
            column = int(data.get("column"))
        except (TypeError, ValueError):
            return "Некорректный столбец."
        if not 0 <= column < 7:
            return "Выбери столбец от 1 до 7."
        row = next((r for r in range(5, -1, -1) if state["board"][r][column] is None), None)
        if row is None:
            return "Этот столбец уже заполнен."
        mark = state.get("marks", {}).get(player_id, role)
        state["board"][row][column] = mark
        state["moves"] = state.get("moves", 0) + 1
        if _four_has_win(state["board"], row, column, mark):
            _set_result(room, player_id, text=f"Победил {players[role]['name']}! Четыре фишки в ряд.")
        elif state["moves"] >= 42:
            _set_result(room, draw=True, text="Ничья! Поле заполнено.")
        else:
            state["turn"] = players[1 - role]["id"]
        room["last_active"] = _now()
        return None

    if room["game"] == "battleship" and action in {
        "battleship_place_ship", "battleship_undo", "battleship_ready"
    }:
        if state.get("phase") != "placing":
            return "Расстановка уже завершена. Начался морской бой."
        placements = state.setdefault("placements", {})
        ready = state.setdefault("ready", {})
        own = placements.setdefault(player_id, [])
        if ready.get(player_id):
            return "Ты уже готов. Дождись второго игрока."

        if action == "battleship_place_ship":
            ship_lengths = (3, 2, 1)
            used_lengths = {len(ship) for ship in own}
            available_lengths = [size for size in ship_lengths if size not in used_lengths]
            if not available_lengths:
                return "Все корабли уже размещены. Нажми «Готов к бою»."
            try:
                length = int(data.get("length"))
            except (TypeError, ValueError):
                return "Не удалось определить размер корабля."
            if length not in available_lengths:
                return "Выбери один из ещё не размещённых кораблей."
            cells = data.get("cells")
            if not _valid_battleship_ship(cells, length):
                return f"Корабль длиной {length} должен стоять ровно по горизонтали или вертикали."
            occupied = {cell for ship in own for cell in ship}
            if occupied.intersection(cells):
                return "Корабли не должны пересекаться. Выбери другие клетки."
            own.append(sorted(cells))
            room["last_active"] = _now()
            return None

        if action == "battleship_undo":
            if not own:
                return "Пока нечего отменять."
            own.pop()
            room["last_active"] = _now()
            return None

        if sorted(len(ship) for ship in own) != [1, 2, 3]:
            return "Сначала размести все три корабля: 3, 2 и 1 клетка."
        ready[player_id] = True
        player_ids = [p["id"] for p in players]
        if all(ready.get(pid) for pid in player_ids):
            state["boards"] = {
                pid: sorted(cell for ship in placements.get(pid, []) for cell in ship)
                for pid in player_ids
            }
            state["phase"] = "battle"
            state["turn"] = (next((p["id"] for p in room["players"] if not p.get("bot")), player_ids[0])
                              if room.get("ai_mode") else secrets.choice(player_ids))
        room["last_active"] = _now()
        return None

    if room["game"] == "battleship" and action == "fire":
        if state.get("phase") != "battle":
            return "Сначала оба игрока должны расставить корабли."
        if state.get("turn") != player_id:
            return "Сейчас ход другого игрока."
        try:
            index = int(data.get("index"))
        except (TypeError, ValueError):
            return "Неверная клетка."
        if not 0 <= index < 25:
            return "Выбери клетку на поле."
        target = next(p["id"] for p in players if p["id"] != player_id)
        if any(shot["by"] == player_id and shot["index"] == index for shot in state["shots"]):
            return "В эту клетку ты уже стрелял."
        hit = index in state["boards"][target]
        state["shots"].append({"by": player_id, "target": target, "index": index, "hit": hit})
        hit_count = sum(1 for shot in state["shots"] if shot["by"] == player_id and shot["target"] == target and shot["hit"])
        if hit_count >= len(state["boards"][target]):
            name = players[role]["name"]
            _set_result(room, player_id, text=f"Победил {name}! Все корабли соперника найдены.")
        else:
            state["turn"] = target
        room["last_active"] = _now()
        return None

    if room["game"] == "colorwheel":
        colors = {"red", "black", "green"}
        if action in {"color_pick", "color_pick_number"}:
            if state.get("phase") != "choose":
                return "Выбор на этот раунд уже закрыт."
            if player_id in state["picks"]:
                return "Ты уже выбрал. Ждём остальных."
            if action == "color_pick":
                color = str(data.get("color", ""))
                if color not in colors:
                    return "Выбери красный, чёрный или зелёный цвет."
                pick = {"kind": "color", "value": color}
            else:
                try:
                    number = int(data.get("number"))
                except (TypeError, ValueError):
                    return "Выбери номер сектора от 0 до 12."
                if not 0 <= number <= 12:
                    return "Номер сектора должен быть от 0 до 12."
                pick = {"kind": "number", "value": number}
            state["picks"][player_id] = pick
            if len(state["picks"]) == len(players):
                result_slot = secrets.randbelow(len(COLOR_WHEEL_SECTOR_COLORS))
                result_color = COLOR_WHEEL_SECTOR_COLORS[result_slot]
                state["result_slot"] = result_slot
                state["result_color"] = result_color
                state["phase"] = "reveal"
                state["last_result"] = {"color": result_color, "slot": result_slot}
                state["round_awards"] = {}
                for pid, guess in state["picks"].items():
                    reward = 0
                    if guess.get("kind") == "number" and int(guess.get("value", -1)) == result_slot:
                        reward = 3
                    elif guess.get("kind") == "color" and guess.get("value") == result_color:
                        reward = 2
                    state["round_awards"][pid] = reward
                    state["scores"][pid] = state["scores"].get(pid, 0) + reward
                if state.get("round", 1) >= state.get("total_rounds", 10):
                    room["finished"] = True
                    best = max(state["scores"].values()) if state["scores"] else 0
                    winner_ids = [p["id"] for p in players if state["scores"].get(p["id"], 0) == best]
                    winners = [p["name"] for p in players if p["id"] in winner_ids]
                    is_draw = len(winner_ids) > 1
                    winner_text = "Победитель: " + ", ".join(winners) if not is_draw else "Ничья между: " + ", ".join(winners)
                    state["result"] = {"result_id": _new_id(12), "text": f"10 раундов завершены! {winner_text}. Очки: {best}.", "winners": winner_ids, "draw": is_draw}
            room["last_active"] = _now()
            return None

        if action == "color_next":
            if room.get("host") != player_id:
                return "Следующий раунд может запустить только ведущий."
            if state.get("phase") != "reveal" or room["finished"]:
                return "Сначала завершите текущий раунд."
            state["round"] = state.get("round", 1) + 1
            state["picks"] = {}
            state["result_color"] = None
            state["result_slot"] = None
            state["last_result"] = None
            state["round_awards"] = {}
            state["phase"] = "choose"
            room["last_active"] = _now()
            return None

    if room["game"] == "blackwhite":
        if action == "blackwhite_pick":
            if state.get("phase") != "choose":
                return "Партия уже завершена."
            if player_id in state["picks"]:
                return "Ты уже выбрал цвет. Ждём остальных."
            color = str(data.get("color", ""))
            if color not in {"black", "white"}:
                return "Выбери чёрный или белый цвет."
            state["picks"][player_id] = color
            if len(state["picks"]) == len(players):
                state["round_picks"] = dict(state["picks"])
                black_count = sum(1 for pick in state["picks"].values() if pick == "black")
                white_count = sum(1 for pick in state["picks"].values() if pick == "white")
                # Pick a random physical point on the wheel, away from the dividing lines.
                # CSS conic-gradient starts at 12 o'clock; the pointer reads the inverse
                # of the disk rotation, so store the rotation needed to land on that point.
                wheel_position = secrets.choice((
                    secrets.randbelow(157) + 12,
                    secrets.randbelow(157) + 192,
                ))
                result = "black" if wheel_position < 180 else "white"
                spin_angle = (360 - wheel_position) % 360
                state["result_color"] = result
                state["spin_angle"] = spin_angle
                state["phase"] = "reveal"
                winner_ids = [pid for pid, pick in state["picks"].items() if result is not None and pick == result]
                winners = [p["name"] for p in players if p["id"] in winner_ids]
                room["finished"] = True
                is_draw = result is None
                result_text = ("Выбор разделился поровну — ничья." if is_draw
                               else "Большинство выбрало " + ("чёрное" if result == "black" else "белое") + ": " + ", ".join(winners) + ".")
                state["result"] = {"result_id": _new_id(12), "text": result_text, "winners": winner_ids, "draw": is_draw}
                for pid in winner_ids:
                    state["scores"][pid] = state["scores"].get(pid, 0) + 1
            room["last_active"] = _now()
            return None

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
            winner_ids = [pid for pid, role in state["roles"].items() if role != "spy"] if suspected == spy_id else ([spy_id] if spy_id else [])
            if suspected == spy_id:
                state["result"] = {"result_id": _new_id(12), "text": "Команда победила! Шпиона вычислили.", "winners": winner_ids}
            else:
                state["result"] = {"result_id": _new_id(12), "text": "Шпион победил! Голосование не раскрыло его.", "winners": winner_ids}
            state["spy_id"] = spy_id
        room["last_active"] = _now()
        return None

    if room["game"] == "crocodile":
        if action in {"draw_line", "draw_lines"}:
            if state.get("phase") != "drawing" or state.get("drawer") != player_id:
                return "Рисовать может только тот, кому показано слово."
            raw_lines = data.get("lines") if action == "draw_lines" else [data.get("line") or {}]
            if not isinstance(raw_lines, list) or not raw_lines or len(raw_lines) > 48:
                return "Некорректный пакет линий."
            strokes = state.setdefault("strokes", [])
            if len(strokes) + len(raw_lines) > 1800:
                return "Слишком много линий. Очисти холст и продолжай."
            allowed_colors = {"#ffffff", "#111111", "#ff5d73", "#ffbd4a", "#70d6a0", "#5ed8e6", "#8d79ff", "#3b82f6"}
            lines = []
            for raw in raw_lines:
                if not isinstance(raw, dict):
                    return "Неверная линия рисунка."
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
                if line["color"] not in allowed_colors:
                    line["color"] = "#ffffff"
                lines.append(line)
            strokes.extend(lines)
            room["last_active"] = _now()
            return {"draw_lines": lines} if action == "draw_lines" else {"draw_line": lines[0]}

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
                return "Отмечать животных может только второй игрок."
            try:
                index = int(data.get("index"))
            except (TypeError, ValueError):
                return "Неверное животное."
            if index not in state["remaining"]:
                return "Это животное уже отмечено."
            if index == state["secret"]:
                _set_result(room, players[0]["id"], text=f"Ты выбрал загаданное животное: {state['animals'][index]}! Первый игрок победил.")
            else:
                state["remaining"].remove(index)
                if len(state["remaining"]) == 1:
                    _set_result(room, players[1]["id"], text=f"Осталось только загаданное животное: {state['animals'][state['secret']]}. Второй игрок победил!")
            room["last_active"] = _now()
            return None

        if action == "guess_animal":
            if role != 1 or state["phase"] != "play":
                return "Угадывать животное может только второй игрок."
            guess = str(data.get("guess", "")).strip()[:60]
            if not guess:
                return "Напиши название животного."
            state["last_guess"] = guess
            if _normalize_word(guess) == _normalize_word(state["animals"][state["secret"]]):
                _set_result(room, players[1]["id"], text=f"Ты угадал животное: {state['animals'][state['secret']]}!")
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

            if action == "list_lobbies":
                _cleanup_expired()
                public_lobbies = []
                for lobby in ROOMS.values():
                    if (
                        not lobby.get("is_public", True)
                        or lobby.get("game") != "lobby"
                        or lobby.get("started")
                        or lobby.get("finished")
                        or lobby.get("ai_mode")
                    ):
                        continue
                    players = lobby.get("players", [])
                    maximum = int(lobby.get("max_players", PARTY_MAX_PLAYERS))
                    if not players or len(players) >= maximum:
                        continue
                    host = _player(lobby, lobby.get("host"))
                    public_lobbies.append({
                        "id": lobby["id"],
                        "host": host.get("name", "Игрок") if host else "Игрок",
                        "host_online": bool(host and host.get("ws") is not None and not host["ws"].closed),
                        "players": [participant.get("name", "Игрок") for participant in players],
                        "count": len(players),
                        "max": maximum,
                        "created": lobby.get("created", 0),
                    })
                public_lobbies.sort(key=lambda item: item["created"], reverse=True)
                await _send(ws, {"type": "lobbies", "rooms": public_lobbies[:30]})
                continue

            if action == "create":
                active_room = ROOMS.get(current_room) if current_room else None
                active_player = _player(active_room, current_player) if active_room and current_player else None
                if active_player and active_player.get("ws") is ws:
                    await _send(ws, {
                        "type": "error",
                        "message": f"Ты уже находишься в комнате {current_room}. Выйди из неё перед созданием новой.",
                    })
                    continue
                created = await _handle_create(ws, data, name)
                if created:
                    current_room, current_player = created
                continue
            if action == "join":
                active_room = ROOMS.get(current_room) if current_room else None
                active_player = _player(active_room, current_player) if active_room and current_player else None
                if active_player and active_player.get("ws") is ws:
                    requested_room = str(data.get("room", "")).strip().upper()
                    if requested_room != current_room:
                        await _send(ws, {
                            "type": "error",
                            "message": f"Ты уже находишься в комнате {current_room}. Выйди из неё перед входом в другую.",
                        })
                    else:
                        await _send(ws, {
                            "type": "joined", "room": current_room,
                            "you": current_player, "game": active_room["game"],
                        })
                        await _send(ws, _safe_state(active_room, current_player))
                    continue
                joined = await _handle_join(ws, data, name)
                if joined:
                    current_room, current_player = joined
                continue
            if action == "leave_room":
                room = ROOMS.get(current_room) if current_room else None
                lock = ROOM_LOCKS.get(current_room) if current_room else None
                if room is not None and lock is not None:
                    async with lock:
                        player = _player(room, current_player)
                        if player and player.get("ws") is ws:
                            room["players"] = [
                                participant for participant in room["players"]
                                if participant.get("id") != current_player
                            ]
                            if room.get("solo_ai_mode"):
                                room["players"] = [
                                    participant for participant in room["players"]
                                    if not participant.get("bot")
                                ]
                                room["solo_ai_mode"] = False
                            if room.get("host") == current_player:
                                room["host"] = room["players"][0]["id"] if room["players"] else None
                            if not room["players"]:
                                task = TERRITORY_TASKS.pop(current_room, None)
                                if task is not None:
                                    task.cancel()
                                skribbl_task = SKRIBBL_TASKS.pop(current_room, None)
                                if skribbl_task is not None:
                                    skribbl_task.cancel()
                                ROOMS.pop(current_room, None)
                                ROOM_LOCKS.pop(current_room, None)
                            else:
                                old_task = TERRITORY_TASKS.pop(current_room, None)
                                if old_task is not None:
                                    old_task.cancel()
                                old_skribbl_task = SKRIBBL_TASKS.pop(current_room, None)
                                if old_skribbl_task is not None:
                                    old_skribbl_task.cancel()
                                room["game"] = "lobby"
                                room["game_revision"] = room.get("game_revision", 0) + 1
                                room["max_players"] = PARTY_MAX_PLAYERS
                                room["state"] = _initial_game_state("lobby")
                                room["started"] = False
                                room["finished"] = False
                                room["rematch_ready"] = []
                                room["last_active"] = _now()
                                await _broadcast(room)
                current_room = None
                current_player = None
                await _send(ws, {"type": "left"})
                continue
            if action == "magic_ball":
                await _send(ws, {"type": "magic_ball_result", "answer": secrets.choice(MAGIC_ANSWERS)})
                continue
            if current_room and current_player:
                room = ROOMS.get(current_room)
                lock = ROOM_LOCKS.get(current_room)
                if room is None or lock is None:
                    current_room = None
                    current_player = None
                    await _send(ws, {"type": "error", "message": "Комната уже закрыта. Создай новую или войди по актуальному коду."})
                    continue
                async with lock:
                    player = _player(room, current_player)
                    if player is None or player.get("ws") is not ws:
                        await ws.close(code=4001, message=b"Connection replaced")
                        break
                    request_id = str(data.get("request_id", "")).strip()[:80]
                    if request_id:
                        recent_ids = player.setdefault("recent_action_ids", [])
                        if request_id in recent_ids:
                            _schedule_send(ws, {"type": "action_ack", "request_id": request_id})
                            _schedule_send(ws, _safe_state(room, current_player))
                            continue
                        recent_ids.append(request_id)
                        del recent_ids[:-256]
                    try:
                        outcome = await _handle_room_action(room, current_player, action, data)
                        croc_visible_before_ai = None
                        if room.get("game") == "crocodile" and isinstance(outcome, dict) and (
                            "draw_line" in outcome or "draw_lines" in outcome
                        ):
                            croc_state = room["state"]
                            croc_visible_before_ai = (
                                croc_state.get("phase"),
                                croc_state.get("last_guess"),
                                dict(croc_state.get("scores", {})),
                                croc_state.get("deadline"),
                                croc_state.get("round_result"),
                            )
                        if not isinstance(outcome, str):
                            _advance_ai(room)
                        if room.get("finished"):
                            result = room.get("state", {}).get("result")
                            if isinstance(result, dict):
                                result.setdefault("result_id", secrets.token_hex(8))
                        if isinstance(outcome, dict) and "room_reaction" in outcome:
                            payload = {"type": "reaction", **outcome["room_reaction"]}
                            for participant in tuple(room["players"]):
                                _schedule_send(participant.get("ws"), payload)
                        elif isinstance(outcome, str):
                            await _send(ws, {"type": "error", "message": outcome})
                        elif isinstance(outcome, dict) and outcome.get("blockblast_drag"):
                            await _broadcast(room, exclude_ws=ws)
                        elif isinstance(outcome, dict) and outcome.get("territory_direction"):
                            # Direction is consumed by the next 50 ms input poll.
                            # Avoid serializing and broadcasting the full 72×42 board per key.
                            pass
                        elif isinstance(outcome, dict) and "canvas_background" in outcome:
                            await _broadcast(room)
                        elif isinstance(outcome, dict) and "draw_fill" in outcome:
                            payload = {
                                "type": "draw_fill",
                                "fill": outcome["draw_fill"],
                                "from": current_player,
                            }
                            for participant in tuple(room["players"]):
                                _schedule_send(participant.get("ws"), payload)
                        elif isinstance(outcome, dict) and (
                            "draw_line" in outcome or "draw_lines" in outcome
                        ):
                            # Drawing is rendered locally immediately. Send compact batches
                            # to peers without blocking the room lock on network writes.
                            lines = outcome.get("draw_lines") or [outcome.get("draw_line")]
                            payload = {
                                "type": "draw_lines",
                                "lines": lines,
                                "from": current_player,
                            }
                            for participant in tuple(room["players"]):
                                if room.get("game") == "crocodile" and participant.get("id") == current_player:
                                    continue
                                _schedule_send(participant.get("ws"), payload)
                            if room.get("game") == "crocodile":
                                croc_state = room["state"]
                                croc_visible_after_ai = (
                                    croc_state.get("phase"),
                                    croc_state.get("last_guess"),
                                    dict(croc_state.get("scores", {})),
                                    croc_state.get("deadline"),
                                    croc_state.get("round_result"),
                                )
                                if croc_visible_after_ai != croc_visible_before_ai:
                                    await _broadcast(room)
                            elif room.get("game") not in {"canvas", "skribbl"}:
                                await _broadcast(room)
                        elif isinstance(outcome, dict) and outcome.get("clear_canvas"):
                            for participant in tuple(room["players"]):
                                _schedule_send(participant.get("ws"), {"type": "clear_canvas"})
                            await _broadcast(room)
                        else:
                            await _broadcast(room)
                    except Exception:
                        import logging
                        logging.exception(
                            "UGRAX WebSocket action failed: room=%s player=%s action=%s",
                            current_room, current_player, action,
                        )
                        await _send(ws, {
                            "type": "error",
                            "message": "Не удалось выполнить действие. Состояние игры синхронизировано — попробуй ещё раз.",
                        })
                        await _send(ws, _safe_state(room, current_player))
                    finally:
                        if request_id:
                            _schedule_send(ws, {"type": "action_ack", "request_id": request_id})
        elif msg.type == WSMsgType.ERROR:
            break

    if current_room:
        room_id = current_room
        room = ROOMS.get(room_id)
        lock = ROOM_LOCKS.get(room_id)
        changed = False
        if room is not None and lock is not None:
            async with lock:
                # A reconnect or room cleanup may have replaced this room while
                # the socket was closing. Only detach this exact live session.
                current_room_state = ROOMS.get(room_id)
                player = _player(current_room_state, current_player) if current_room_state is room else None
                if player and player.get("ws") is ws:
                    player["ws"] = None
                    if room.get("game") == "blockblast":
                        drags = room.get("state", {}).get("active_drags", {})
                        room["state"]["active_drags"] = {
                            slot: drag for slot, drag in drags.items()
                            if drag.get("player_id") != current_player
                        }
                    room["last_active"] = _now()
                    changed = True
            if changed and ROOMS.get(room_id) is room:
                await _broadcast(room)
    _cleanup_ws_send_state(ws)
    return ws


async def games_page(request):
    if not INDEX_FILE.exists():
        raise web.HTTPInternalServerError(text="games.html is missing next to bot.py")
    response = web.FileResponse(INDEX_FILE)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


async def games_health(request):
    _cleanup_expired()
    return web.json_response({"status": "ok", "rooms": len(ROOMS)})


def setup_games_web(app):
    """Register the UGRAX Games website and WebSocket endpoint on bot's aiohttp app."""
    app.router.add_static("/games/assets/", BASE_DIR / "assets", show_index=False)
    app.router.add_get("/games", games_page)
    app.router.add_get("/games/", games_page)
    app.router.add_get("/games/ws", games_websocket)
    app.router.add_get("/games/health", games_health)
    setup_hide_seek(app)
