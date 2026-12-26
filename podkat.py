
import os
import random
import sqlite3
import uuid
from pathlib import Path

import aiohttp

from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultPhoto,
    InlineQueryResultGif,
    InputTextMessageContent,
)

DB_PATH = os.getenv("PODKAT_DB_PATH", "podkat.db")
TENOR_API_KEY = os.getenv("TENOR_API_KEY", "")

QUESTIONS = {
    "день": [
        "Как день прошёл? Было сегодня что-нибудь интересное?",
        "Что сегодня подняло тебе настроение?",
        "Какое событие за сегодня запомнилось больше всего?",
        "Устал сегодня или день прошёл спокойно?",
        "Чего сегодня хотелось больше всего?",
        "Удалось сделать всё что планировал?",
        "С кем сегодня было приятнее всего общаться?",
        "Что бы ты хотел изменить в сегодняшнем дне?",
        "Какое у тебя сейчас настроение?",
        "Сегодня был хороший день или так себе?",
        "Чего тебе сегодня не хватило?",
        "Что сегодня было самым неожиданным?",
        "Хотелось бы сейчас куда-нибудь уехать?",
        "Что бы ты сейчас хотел услышать?",
        "Есть о чём сегодня долго думал?",
        "Как прошла твоя неделя?",
        "Что сегодня заставило тебя улыбнуться?",
        "Если бы можно было повторить сегодняшний день ты бы согласился?",
        "Чего ждёшь от завтрашнего дня?",
        "Какое событие сегодня хотелось бы запомнить?",
        "Сегодня больше хотелось отдыхать или гулять?",
        "Что сегодня было самым приятным?",
        "Удалось сегодня поговорить с кем-то интересным?",
        "Что сейчас больше всего занимает твои мысли?",
    ],

    "отношения": [
        "Что для тебя самое важное в отношениях?",
        "Смог бы встречаться с человеком на расстоянии?",
        "Кто должен первым писать после ссоры?",
        "Можно ли вернуть доверие после обмана?",
        "Что важнее любовь или доверие?",
        "Ты больше веришь словам или поступкам?",
        "Считаешь ревность проявлением любви?",
        "Что хуже игнор или холодное общение?",
        "Как понять что человек действительно дорожит тобой?",
        "Может ли дружба перерасти в любовь?",
        "Нужно ли рассказывать друг другу абсолютно всё?",
        "Что никогда нельзя допускать в отношениях?",
        "Ты бы сделал первый шаг после ссоры?",
        "Как думаешь отношения могут начаться с дружбы?",
        "Что важнее проводить время вместе или переписываться?",
        "Можно ли любить человека и не доверять ему?",
        "Какой поступок может разрушить отношения?",
        "Что делает отношения крепкими?",
        "Должны ли у каждого быть личные границы?",
        "Можно ли простить один и тот же поступок несколько раз?",
        "Как думаешь противоположности притягиваются?",
        "Что для тебя означает верность?",
        "Сколько времени нужно чтобы узнать человека?",
    ],

    "любовь": [
        "Веришь в любовь с первого взгляда?",
        "Что может заставить тебя влюбиться?",
        "Как думаешь любовь может длиться всю жизнь?",
        "Ты когда-нибудь скучал по человеку просто так?",
        "Что романтичнее прогулка ночью или встреча на рассвете?",
        "Какой самый приятный комплимент можно услышать?",
        "Веришь что у каждого есть свой человек?",
        "Что важнее внешность или характер?",
        "Ты бы признался в чувствах первым?",
        "Можно ли влюбиться по переписке?",
        "Какой поступок может растопить твоё сердце?",
        "Ты больше любишь говорить о чувствах или показывать их?",
        "Как понять что человек тебе действительно нравится?",
        "Что милее держаться за руки или гулять вместе?",
        "Может ли одна встреча изменить всё?",
        "Что для тебя значит настоящая любовь?",
        "Любовь должна быть спокойной или яркой?",
        "Какой момент с любимым человеком хотелось бы запомнить?",
        "Ты веришь в судьбу?",
        "Что важнее красивые слова или маленькие поступки?",
    ],

    "знакомство": [
        "Тебе легко первым начинать разговор?",
        "Что первое замечаешь в новом человеке?",
        "Любишь знакомиться в интернете?",
        "Какая тема разговора тебе никогда не надоедает?",
        "Ты больше любишь слушать или рассказывать?",
        "Какой человек сразу вызывает доверие?",
        "Что может испортить первое впечатление?",
        "Тебе проще общаться лично или в переписке?",
        "Любишь долгие разговоры перед сном?",
        "Ты быстро привыкаешь к новым людям?",
        "Какой самый необычный вопрос тебе задавали?",
        "С кем тебе легче общаться с тихими или активными людьми?",
        "Что помогает тебе раскрыться перед человеком?",
        "Ты часто пишешь первым?",
        "Как думаешь случайные знакомства бывают судьбоносными?",
    ],

    "пара": [
        "Куда бы ты хотел отправиться вдвоём?",
        "Кто в паре должен выбирать фильм?",
        "Какой идеальный вечер для двоих?",
        "Кто должен первым мириться после ссоры?",
        "Любишь совместные прогулки?",
        "Что лучше домашний вечер или прогулка по городу?",
        "Какой подарок был бы самым приятным?",
        "Нужно ли устраивать свидания спустя много лет?",
        "Паре обязательно иметь общие увлечения?",
        "Что важнее совместные планы или личное пространство?",
        "Какое свидание ты бы никогда не забыл?",
        "Любишь неожиданные сюрпризы?",
        "Кто должен выбирать место для свидания?",
        "Что делает отношения по-настоящему крепкими?",
        "Хотел бы путешествовать вместе?",
    ],

    "подкат": [
        "Ты случайно не умеешь останавливать время? Рядом с тобой оно летит незаметно",
        "Можно задать вопрос? Почему после нашего общения настроение становится лучше?",
        "Ты всегда такой интересный человек или мне сегодня повезло?",
        "Я хотел придумать повод написать тебе но решил просто написать",
        "Как думаешь случайности существуют? А то я рад что мы познакомились",
        "У тебя есть секрет как так легко поднимать настроение?",
        "Можно узнать тебя поближе? Кажется нам есть о чём поговорить",
        "Ты веришь в совпадения? Мне кажется наше знакомство не просто так",
        "Можно украсть немного твоего времени для хорошего разговора?",
        "Кажется мне нужен повод написать тебе каждый день",
        "Ты умеешь делать обычный день немного лучше",
        "Как насчёт того чтобы однажды вместе встретить закат?",
        "Мне кажется с тобой даже обычный разговор может стать особенным",
        "Можно познакомиться поближе? Ты показался мне интересным человеком",
        "У тебя случайно нет свободного места для ещё одного приятного знакомства?",
    ],

    "настроение": [
        "Что может моментально поднять тебе настроение?",
        "Когда тебе грустно ты хочешь побыть один или поговорить?",
        "Чего тебе сейчас больше всего хочется?",
        "Ты часто скрываешь своё настоящее настроение?",
        "Что помогает отвлечься от плохого дня?",
        "Когда ты последний раз смеялся до слёз?",
        "Какой момент заставляет тебя чувствовать себя счастливым?",
        "Любишь когда о тебе заботятся без просьб?",
        "Что может сделать твой день намного лучше?",
        "Ты больше живёшь сегодняшним днём или думаешь о будущем?",
        "Какой человек способен успокоить тебя одним сообщением?",
        "Тебе нравится когда спрашивают как ты себя чувствуешь?",
        "Что сейчас сделало бы тебя немного счастливее?",
        "Ты легко рассказываешь о своих переживаниях?",
        "Какой маленький поступок может сильно порадовать тебя?",
    ],
}

ALIASES = {
    "день": "день",
    "дня": "день",
    "как день": "день",
    "отношения": "отношения",
    "отношение": "отношения",
    "любовь": "любовь",
    "любви": "любовь",
    "знакомство": "знакомство",
    "знакомства": "знакомство",
    "пара": "пара",
    "для пары": "пара",
    "подкат": "подкат",
    "подкаты": "подкат",
    "настроение": "настроение",
}

CATEGORY_TITLES = {
    "день": "🌤 Вопрос про день",
    "отношения": "❤️ Вопрос про отношения",
    "любовь": "💕 Вопрос про любовь",
    "знакомство": "💬 Вопрос для знакомства",
    "пара": "🥰 Вопрос для пары",
    "подкат": "💌 Случайный подкат",
    "настроение": "💭 Вопрос про настроение",
}

PHOTO_ALIASES = {
    "мопс": "all",
    "мопсы": "all",
    "милыймопс": "cute",
    "милый мопс": "cute",
    "смешноймопс": "funny",
    "смешной мопс": "funny",
}

GIF_ALIASES = {
    "гифмопс",
    "гиф мопс",
    "гифки мопсов",
    "гифмопсы",
}


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def connect_db():
    path = Path(DB_PATH)
    if str(path.parent) != ".":
        path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH, timeout=30)


def init_database():
    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS question_history (
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                question TEXT NOT NULL,
                PRIMARY KEY (user_id, category, question)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS media_history (
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                url TEXT NOT NULL,
                PRIMARY KEY (user_id, category, url)
            )
        """)
        db.commit()


init_database()


def get_question(user_id, category):
    questions = QUESTIONS[category]

    with connect_db() as db:
        used = {
            row[0] for row in db.execute(
                "SELECT question FROM question_history "
                "WHERE user_id=? AND category=?",
                (user_id, category)
            ).fetchall()
        }

        available = [q for q in questions if q not in used]

        if not available:
            db.execute(
                "DELETE FROM question_history WHERE user_id=? AND category=?",
                (user_id, category)
            )
            available = list(questions)

        question = random.choice(available)

        db.execute(
            "INSERT INTO question_history VALUES (?, ?, ?)",
            (user_id, category, question)
        )
        db.commit()

    return question


def media_was_used(user_id, category, url):
    with connect_db() as db:
        return db.execute(
            "SELECT 1 FROM media_history WHERE user_id=? AND category=? AND url=?",
            (user_id, category, url)
        ).fetchone() is not None


def save_media(user_id, category, url):
    with connect_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO media_history VALUES (?, ?, ?)",
            (user_id, category, url)
        )
        db.commit()


# --------------------------------------------------
# PUG PHOTOS
# --------------------------------------------------

async def get_pug_photo(user_id, category):
    timeout = aiohttp.ClientTimeout(total=12)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for _ in range(10):
            try:
                async with session.get(
                    "https://dog.ceo/api/breed/pug/images/random"
                ) as response:
                    if response.status != 200:
                        continue

                    data = await response.json()
                    url = data.get("message")

                    if not url or not url.lower().endswith(
                        (".jpg", ".jpeg", ".png")
                    ):
                        continue

                    if media_was_used(user_id, category, url):
                        continue

                    save_media(user_id, category, url)
                    return url

            except (aiohttp.ClientError, TimeoutError, ValueError):
                continue

    return None


async def pug_photo_result(query, category):
    user_id = query.from_user.id
    url = await get_pug_photo(user_id, category)

    if not url:
        result = InlineQueryResultArticle(
            id=str(uuid.uuid4()),
            title="🐶 Пока нет новой фотографии",
            description="Попробуй ещё раз",
            input_message_content=InputTextMessageContent(
                message_text="🐶 Не удалось получить фотографию мопса. Попробуй ещё раз!"
            )
        )
    else:
        title = {
            "all": "🐶 Случайный мопс",
            "cute": "🥰 Милый мопс",
            "funny": "😂 Случайный мопс",
        }.get(category, "🐶 Мопс")

        result = InlineQueryResultPhoto(
            id=str(uuid.uuid4()),
            photo_url=url,
            thumbnail_url=url,
            title=title,
            description="Случайная фотография мопса"
        )

    await query.answer(
        [result],
        cache_time=0,
        is_personal=True
    )


# --------------------------------------------------
# PUG GIFS
# --------------------------------------------------

async def get_pug_gif(user_id):
    if not TENOR_API_KEY:
        return None

    timeout = aiohttp.ClientTimeout(total=15)
    params = {
        "key": TENOR_API_KEY,
        "client_key": "UGRAXGames",
        "q": "funny pug dog",
        "limit": 20,
        "media_filter": "gif",
    }

    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.get(
                "https://tenor.googleapis.com/v2/search",
                params=params
            ) as response:
                if response.status != 200:
                    return None

                data = await response.json()
                results = data.get("results", [])

                random.shuffle(results)

                for item in results:
                    formats = item.get("media_formats", {})
                    gif = formats.get("gif", {})
                    thumb = formats.get("tinygif") or formats.get("gif", {})
                    url = gif.get("url")
                    thumbnail = thumb.get("url")

                    if not url or not thumbnail:
                        continue

                    if media_was_used(user_id, "gif", url):
                        continue

                    save_media(user_id, "gif", url)
                    return url, thumbnail

                # Все найденные GIF уже показывались — начинаем новый цикл
                if results:
                    with connect_db() as db:
                        db.execute(
                            "DELETE FROM media_history WHERE user_id=? AND category=?",
                            (user_id, "gif")
                        )
                        db.commit()

                    item = random.choice(results)
                    formats = item.get("media_formats", {})
                    gif = formats.get("gif", {})
                    thumb = formats.get("tinygif") or gif
                    url = gif.get("url")
                    thumbnail = thumb.get("url")

                    if url and thumbnail:
                        save_media(user_id, "gif", url)
                        return url, thumbnail

        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None

    return None


async def pug_gif_result(query):
    media = await get_pug_gif(query.from_user.id)

    if not media:
        if not TENOR_API_KEY:
            message = (
                "🐶 Для GIF с мопсами пока не настроен источник.\n\n"
                "Нужно добавить TENOR_API_KEY в Environment на Render."
            )
        else:
            message = "🐶 Не получилось загрузить GIF. Попробуй ещё раз."

        result = InlineQueryResultArticle(
            id=str(uuid.uuid4()),
            title="🐶 GIF с мопсом",
            description="Источник GIF временно недоступен",
            input_message_content=InputTextMessageContent(
                message_text=message
            )
        )
    else:
        gif_url, thumbnail_url = media
        result = InlineQueryResultGif(
            id=str(uuid.uuid4()),
            gif_url=gif_url,
            thumbnail_url=thumbnail_url,
            title="🐶 Смешной мопс"
        )

    await query.answer(
        [result],
        cache_time=0,
        is_personal=True
    )


# --------------------------------------------------
# MAIN INLINE HANDLER
# --------------------------------------------------

async def handle_podkat_inline(query: InlineQuery) -> bool:
    search = " ".join(query.query.strip().lower().split())

    category = ALIASES.get(search)

    if category:
        question = get_question(query.from_user.id, category)

        result = InlineQueryResultArticle(
            id=str(uuid.uuid4()),
            title=CATEGORY_TITLES[category],
            description=question,
            input_message_content=InputTextMessageContent(
                message_text=question
            )
        )

        await query.answer(
            [result],
            cache_time=0,
            is_personal=True
        )
        return True

    if search in PHOTO_ALIASES:
        await pug_photo_result(query, PHOTO_ALIASES[search])
        return True

    if search in GIF_ALIASES:
        await pug_gif_result(query)
        return True

    return False
