import os
import asyncio
import random
import string
from datetime import datetime
from dotenv import load_dotenv

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x]

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

DB_PATH = "tashdrop_game.db"

# ==================== ДЕФОЛТНЫЕ ВОПРОСЫ (гарантированно 4 варианта) ====================
DEFAULT_QUESTIONS = [
    {
        "q": "Что означает TD в названии бренда TashDrop?",
        "options": ["TashDrop", "Top Drop", "Trendy Design", "True Drop"],
        "correct": 0
    },
    {
        "q": "Какая главная фишка сумок TashDrop?",
        "options": ["Место под ноутбук или планшет A5", "Встроенный powerbank", "Полная водозащита", "Складная конструкция"],
        "correct": 0
    },
    {
        "q": "Какой стиль у основного канала TashDrop?",
        "options": ["Old Money Casual", "Яркий Streetwear", "Спорт-шик", "Techwear"],
        "correct": 0
    },
    {
        "q": "Сколько баллов нужно, чтобы получить максимальную скидку 20%?",
        "options": ["100 баллов", "150 баллов", "200 баллов", "300 баллов"],
        "correct": 2
    },
    {
        "q": "Сколько вопросов в одном квизе?",
        "options": ["5 вопросов", "8 вопросов", "10 вопросов", "12 вопросов"],
        "correct": 2
    },
    {
        "q": "Сколько баллов даёт один правильный ответ?",
        "options": ["1 балл", "2 балла", "5 баллов", "10 баллов"],
        "correct": 0
    },
    {
        "q": "Можно ли потратить накопленные за всё время баллы на промокод?",
        "options": ["Да, можно", "Нет, только текущие баллы"],
        "correct": 1
    },
    {
        "q": "Какой стиль у второго второстепенного канала?",
        "options": ["Old Money", "Modern Youth", "Couple Gifting", "Luxury"],
        "correct": 1
    },
    {
        "q": "Для чего создан третий канал (парень + девушка)?",
        "options": ["Продажа сумок", "Реклама подарков на праздники", "Brainrot контент", "Отзывы покупателей"],
        "correct": 1
    },
    {
        "q": "Максимальная скидка, которую можно получить в этом боте?",
        "options": ["10%", "15%", "20%", "30%"],
        "correct": 2
    },
]

questions_pool = []

class AddQuestion(StatesGroup):
    waiting_for_question = State()
    waiting_for_options = State()
    waiting_for_correct = State()

async def load_questions_from_db():
    global questions_pool
    questions_pool = []
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, question_text, option1, option2, option3, option4, correct_index FROM questions"
        )
        rows = await cur.fetchall()
        for row in rows:
            questions_pool.append({
                "id": row[0],
                "q": row[1],
                "options": [row[2], row[3], row[4], row[5]],
                "correct": row[6]
            })

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            current_points INTEGER DEFAULT 0,
            lifetime_points INTEGER DEFAULT 0
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_answered (
            user_id INTEGER,
            question_id INTEGER,
            PRIMARY KEY (user_id, question_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS promos (
            code TEXT PRIMARY KEY,
            user_id INTEGER,
            discount_percent INTEGER,
            created_at TEXT,
            status TEXT DEFAULT 'active'
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_text TEXT NOT NULL,
            option1 TEXT NOT NULL,
            option2 TEXT NOT NULL,
            option3 TEXT NOT NULL,
            option4 TEXT NOT NULL,
            correct_index INTEGER NOT NULL CHECK(correct_index IN (0,1,2,3))
        )""")
        await db.commit()

    await load_questions_from_db()

    # Добавляем дефолтные вопросы, если таблица пустая
    if len(questions_pool) == 0:
        async with aiosqlite.connect(DB_PATH) as db:
            for q in DEFAULT_QUESTIONS:
                if len(q["options"]) != 4:
                    continue
                try:
                    await db.execute("""
                        INSERT INTO questions (question_text, option1, option2, option3, option4, correct_index)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        q["q"],
                        q["options"][0],
                        q["options"][1],
                        q["options"][2],
                        q["options"][3],
                        q["correct"]
                    ))
                except Exception as e:
                    print(f"Ошибка при добавлении вопроса: {e}")
            await db.commit()
        await load_questions_from_db()
        print(f"Добавлено {len(questions_pool)} дефолтных вопросов в базу данных.")

async def notify_admins(text: str):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except:
            pass

# ==================== КОМАНДЫ ====================

@dp.message(Command("start"))
async def cmd_start(message: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?,?,?)",
            (message.from_user.id, message.from_user.username, message.from_user.first_name)
        )
        await db.commit()

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎯 Пройти квиз", callback_data="start_quiz")],
        [InlineKeyboardButton(text="💰 Мои баллы", callback_data="show_balance")],
        [InlineKeyboardButton(text="🎁 Получить промокод", callback_data="redeem_menu")],
        [InlineKeyboardButton(text="🏆 Топ игроков", callback_data="show_leaderboard")]
    ])
    await message.answer(
        "🎒 <b>Добро пожаловать в TashDrop Game</b>\n\n"
        "Проходи квизы → копи баллы → получай скидки до <b>20%</b>.\n\n"
        "• Текущие баллы можно потратить на промокод\n"
        "• Всего накоплено — только для статистики",
        reply_markup=kb
    )

@dp.callback_query(F.data == "show_balance")
async def cb_balance(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT current_points, lifetime_points FROM users WHERE user_id = ?",
            (callback.from_user.id,)
        )
        row = await cur.fetchone()
        current = row[0] if row else 0
        lifetime = row[1] if row else 0

    percent = min(current // 10, 20)
    await callback.message.edit_text(
        f"💰 <b>Твои баллы</b>\n\n"
        f"Текущие (можно потратить): <b>{current}/200</b>\n"
        f"Всего накоплено: <b>{lifetime}</b>\n\n"
        f"Доступная скидка: <b>{percent}%</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="back_to_menu")]
        ])
    )
    await callback.answer()

@dp.callback_query(F.data == "back_to_menu")
async def cb_back(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎯 Пройти квиз", callback_data="start_quiz")],
        [InlineKeyboardButton(text="💰 Мои баллы", callback_data="show_balance")],
        [InlineKeyboardButton(text="🎁 Получить промокод", callback_data="redeem_menu")],
        [InlineKeyboardButton(text="🏆 Топ игроков", callback_data="show_leaderboard")]
    ])
    await callback.message.edit_text("🎒 <b>TashDrop Game</b>", reply_markup=kb)
    await callback.answer()

# ==================== КВИЗ ====================

active_quizzes = {}

@dp.callback_query(F.data == "start_quiz")
async def cb_start_quiz(callback: CallbackQuery):
    user_id = callback.from_user.id
    if user_id in active_quizzes:
        await callback.answer("У тебя уже идёт квиз.")
        return

    if len(questions_pool) < 10:
        await callback.message.answer("Пока недостаточно вопросов в базе.")
        await callback.answer()
        return

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT question_id FROM user_answered WHERE user_id = ?", (user_id,))
        answered = {r[0] for r in await cur.fetchall()}

    available = [q for q in questions_pool if q["id"] not in answered]
    if len(available) < 10:
        await callback.message.answer("Ты уже ответил почти на все вопросы!")
        await callback.answer()
        return

    selected = random.sample(available, 10)
    active_quizzes[user_id] = {"questions": selected, "idx": 0, "score": 0}
    await send_question(callback, user_id)
    await callback.answer()

async def send_question(callback_or_msg, user_id):
    data = active_quizzes[user_id]
    q = data["questions"][data["idx"]]
    bar = "█" * (data["idx"] + 1) + "░" * (9 - data["idx"])
    progress = f"Вопрос {data['idx']+1} из 10   [{bar}] {(data['idx']+1)*10}%"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=opt, callback_data=f"ans_{q['id']}_{i}")]
        for i, opt in enumerate(q["options"])
    ])
    text = f"{progress}\n\n{q['q']}"

    if isinstance(callback_or_msg, CallbackQuery):
        await callback_or_msg.message.edit_text(text, reply_markup=kb)
    else:
        await callback_or_msg.answer(text, reply_markup=kb)

@dp.callback_query(F.data.startswith("ans_"))
async def answer_handler(callback: CallbackQuery):
    user_id = callback.from_user.id
    if user_id not in active_quizzes:
        await callback.answer("Квиз не активен")
        return

    parts = callback.data.split("_")
    q_id = int(parts[1])
    chosen = int(parts[2])

    data = active_quizzes[user_id]
    current_q = data["questions"][data["idx"]]

    correct = chosen == current_q["correct"]
    if correct:
        data["score"] += 1
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT OR IGNORE INTO user_answered VALUES (?,?)", (user_id, q_id))
            await db.commit()

    feedback = "✅ +1 балл" if correct else f"❌ Правильный: {current_q['options'][current_q['correct']]}"
    data["idx"] += 1

    if data["idx"] < 10:
        await callback.message.edit_text(f"{feedback}\nСчёт: {data['score']}/{data['idx']}")
        await asyncio.sleep(1.1)
        await send_question(callback, user_id)
    else:
        final_score = data["score"]
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                UPDATE users 
                SET current_points = MIN(current_points + ?, 200),
                    lifetime_points = lifetime_points + ?
                WHERE user_id = ?
            """, (final_score, final_score, user_id))
            await db.commit()
            cur = await db.execute(
                "SELECT current_points, lifetime_points FROM users WHERE user_id = ?",
                (user_id,)
            )
            new_current, new_lifetime = await cur.fetchone()

        percent = min(new_current // 10, 20)
        text = (
            f"🎉 <b>Квиз завершён!</b>\n\n"
            f"Правильных ответов: <b>{final_score}/10</b> (+{final_score} баллов)\n\n"
            f"Текущие баллы: <b>{new_current}/200</b>\n"
            f"Всего накоплено: <b>{new_lifetime}</b>\n"
            f"Доступная скидка: <b>{percent}%</b>"
        )

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Вернуться в меню", callback_data="back_to_menu")]
        ])
        await callback.message.edit_text(text, reply_markup=kb)
        del active_quizzes[user_id]
        await callback.answer()

# ==================== ОБМЕН НА ПРОМОКОД ====================

@dp.callback_query(F.data == "redeem_menu")
async def cb_redeem_menu(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT current_points FROM users WHERE user_id = ?", (callback.from_user.id,))
        row = await cur.fetchone()
        current = row[0] if row else 0

    percent = min(current // 10, 20)
    if percent == 0:
        await callback.answer("У тебя пока нет баллов для промокода.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Получить {percent}% скидку", callback_data=f"redeem_{percent}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back_to_menu")]
    ])
    await callback.message.edit_text(
        f"🎁 <b>Получить промокод</b>\n\nУ тебя {current} баллов → доступно {percent}%",
        reply_markup=kb
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("redeem_"))
async def cb_redeem(callback: CallbackQuery):
    user_id = callback.from_user.id
    percent = int(callback.data.split("_")[1])
    needed = percent * 10

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT current_points FROM users WHERE user_id = ?", (user_id,))
        current = (await cur.fetchone())[0]

        if current < needed:
            await callback.answer("Недостаточно баллов!", show_alert=True)
            return

        code = f"TD-{percent}-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

        await db.execute("""
            INSERT INTO promos (code, user_id, discount_percent, created_at, status)
            VALUES (?,?,?,?, 'active')
        """, (code, user_id, percent, datetime.now().isoformat()))
        await db.execute("UPDATE users SET current_points = current_points - ? WHERE user_id = ?", (needed, user_id))
        await db.commit()

    await callback.message.edit_text(
        f"🎁 <b>Промокод создан!</b>\n\nКод: <code>{code}</code>\nСкидка: <b>{percent}%</b>\n\nОтправь код менеджеру."
    )

    username = callback.from_user.username or callback.from_user.first_name
    await notify_admins(f"🆕 Новый промокод: {code} | {percent}% | @{username} (ID: {user_id})")
    await callback.answer()

@dp.callback_query(F.data == "show_leaderboard")
async def cb_leaderboard(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT username, first_name, lifetime_points FROM users ORDER BY lifetime_points DESC LIMIT 10"
        )
        rows = await cur.fetchall()

    text = "🏆 <b>Топ-10 игроков</b>\n\n"
    for i, (u, f, p) in enumerate(rows, 1):
        name = f"@{u}" if u else f
        text += f"{i}. {name} — {p} баллов\n"

    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="back_to_menu")]
    ]))
    await callback.answer()

# ==================== АДМИН КОМАНДЫ ====================

@dp.message(Command("add_question"))
async def cmd_add_question(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer("Введи текст вопроса:")
    await state.set_state(AddQuestion.waiting_for_question)

@dp.message(AddQuestion.waiting_for_question)
async def process_question_text(message: Message, state: FSMContext):
    await state.update_data(question_text=message.text)
    await message.answer("Теперь введи 4 варианта ответа (каждый с новой строки):")
    await state.set_state(AddQuestion.waiting_for_options)

@dp.message(AddQuestion.waiting_for_options)
async def process_options(message: Message, state: FSMContext):
    options = [line.strip() for line in message.text.strip().split("\n") if line.strip()]
    if len(options) != 4:
        await message.answer("Нужно ровно 4 варианта. Попробуй ещё раз.")
        return
    await state.update_data(options=options)
    await message.answer("Какой номер правильного ответа? (1, 2, 3 или 4)")
    await state.set_state(AddQuestion.waiting_for_correct)

@dp.message(AddQuestion.waiting_for_correct)
async def process_correct(message: Message, state: FSMContext):
    try:
        correct = int(message.text) - 1
        if correct not in [0, 1, 2, 3]:
            raise ValueError
    except:
        await message.answer("Введи число от 1 до 4.")
        return

    data = await state.get_data()
    question_text = data["question_text"]
    options = data["options"]

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO questions (question_text, option1, option2, option3, option4, correct_index)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (question_text, options[0], options[1], options[2], options[3], correct))
        await db.commit()

    await load_questions_from_db()
    await message.answer("✅ Вопрос успешно добавлен!")
    await state.clear()

@dp.message(Command("list_questions"))
async def cmd_list_questions(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not questions_pool:
        await message.answer("Вопросов пока нет.")
        return

    text = "📋 <b>Список вопросов:</b>\n\n"
    for q in questions_pool:
        text += f"ID {q['id']}: {q['q']}\n\n"
    await message.answer(text)

@dp.message(Command("delete_question"))
async def cmd_delete_question(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("Использование: /delete_question <id>")
        return
    try:
        q_id = int(args[1])
    except:
        await message.answer("ID должен быть числом.")
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM questions WHERE id = ?", (q_id,))
        await db.commit()

    await load_questions_from_db()
    await message.answer(f"✅ Вопрос с ID {q_id} удалён.")

@dp.message(Command("progress"))
async def cmd_progress(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("Использование: /progress <user_id>")
        return
    try:
        uid = int(args[1])
    except:
        return await message.answer("Неверный ID")

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT username, first_name, current_points, lifetime_points FROM users WHERE user_id = ?",
            (uid,)
        )
        row = await cur.fetchone()
        if not row:
            return await message.answer("Пользователь не найден")
        username, first_name, cur_pts, life_pts = row

    name = f"@{username}" if username else first_name
    percent = min(cur_pts // 10, 20)
    await message.answer(
        f"👤 <b>{name}</b> (ID: {uid})\n"
        f"Текущие баллы: <b>{cur_pts}/200</b> ({percent}%)\n"
        f"Всего накоплено: <b>{life_pts}</b>"
    )

@dp.message(Command("invalidate"))
async def cmd_invalidate(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    args = message.text.split()
    if len(args) < 2:
        return await message.answer("Использование: /invalidate CODE")
    code = args[1]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE promos SET status = 'invalidated' WHERE code = ?", (code,))
        await db.commit()
    await message.answer(f"✅ Промокод {code} аннулирован.")

@dp.message(Command("pending"))
async def cmd_pending(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT code, user_id, discount_percent FROM promos WHERE status = 'active'")
        rows = await cur.fetchall()
    if not rows:
        return await message.answer("Нет активных промокодов.")
    text = "📋 <b>Активные промокоды:</b>\n"
    for code, uid, perc in rows:
        text += f"• {code} — {perc}% (user {uid})\n"
    await message.answer(text)

async def main():
    await init_db()
    print("=" * 55)
    print("🎮 TashDrop Game Bot успешно запущен!")
    print("\nДоступные команды:")
    print("  /start")
    print("  Кнопки в меню: Пройти квиз, Мои баллы, Получить промокод, Топ игроков")
    print("=" * 55)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())