import logging
import os
import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

try:
    from bot.database.db import get_db
    from bot.keyboards.inline_kb import admin_panel_keyboard
    from bot.keyboards.reply_kb import main_menu_keyboard
    from bot.states.fsm import CreateTestFSM
except ModuleNotFoundError:
    # Fallback for direct run from inside bot/ directory.
    from database.db import get_db
    from keyboards.inline_kb import admin_panel_keyboard
    from keyboards.reply_kb import main_menu_keyboard
    from states.fsm import CreateTestFSM


logger = logging.getLogger(__name__)
router = Router(name="admin")


def get_admin_ids() -> set[int]:
    raw_ids = os.getenv("ADMIN_IDS", "")
    admin_ids: set[int] = set()

    for part in raw_ids.split(","):
        value = part.strip()
        if not value:
            continue
        try:
            admin_ids.add(int(value))
        except ValueError:
            logger.warning("Invalid ADMIN_IDS value ignored: %s", value)

    return admin_ids


def is_admin(user_id: int) -> bool:
    return user_id in get_admin_ids()


QUESTION_BLOCK_PATTERN = re.compile(
    r"^Q:\s*(?P<question>.+?)\s*$\n"
    r"^A\)\s*(?P<option_a>.+?)\s*$\n"
    r"^B\)\s*(?P<option_b>.+?)\s*$\n"
    r"^C\)\s*(?P<option_c>.+?)\s*$\n"
    r"^D\)\s*(?P<option_d>.+?)\s*$\n"
    r"^Correct:\s*(?P<correct>[ABCD])\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def parse_questions_block(raw_text: str) -> list[dict[str, str]]:
    """Parse admin text into question dictionaries.

    Expected repeated block format (separate blocks by empty line):
    Q: Question text
    A) Option A
    B) Option B
    C) Option C
    D) Option D
    Correct: B
    """
    text = raw_text.strip()
    if not text:
        return []

    chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n+", text) if chunk.strip()]
    parsed: list[dict[str, str]] = []

    for chunk in chunks:
        match = QUESTION_BLOCK_PATTERN.fullmatch(chunk)
        if not match:
            continue

        parsed.append(
            {
                "question_text": match.group("question").strip(),
                "option_a": match.group("option_a").strip(),
                "option_b": match.group("option_b").strip(),
                "option_c": match.group("option_c").strip(),
                "option_d": match.group("option_d").strip(),
                "correct_option": match.group("correct").strip().upper(),
            }
        )

    return parsed


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    await show_admin_panel(message)


@router.message(F.text == "⚙️ Admin Panel")
async def admin_panel_button(message: Message) -> None:
    await show_admin_panel(message)


async def show_admin_panel(message: Message) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu bo'lim faqat adminlar uchun.")
        return

    await message.answer(
        "⚙️ <b>Admin Panel</b>\nKerakli amalni tanlang.",
        parse_mode="HTML",
        reply_markup=admin_panel_keyboard(),
    )


@router.callback_query(F.data == "admin:add_test")
async def cb_admin_add_test(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.from_user or not callback.message:
        return

    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return

    await state.set_state(CreateTestFSM.waiting_for_title)
    await callback.message.answer("Yangi test nomini yuboring (Title):\nBekor qilish: /cancel")
    await callback.answer()


@router.callback_query(F.data == "admin:add_questions")
async def cb_admin_add_questions(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.from_user or not callback.message:
        return

    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return

    await state.set_state(CreateTestFSM.waiting_for_test_id)
    await callback.message.answer(
        "Savollar qaysi testga qo'shiladi? Test ID ni yuboring.\n"
        "Masalan: 3\n"
        "Bekor qilish: /cancel"
    )
    await callback.answer()


@router.message(Command("cancel"), CreateTestFSM.waiting_for_title)
@router.message(Command("cancel"), CreateTestFSM.waiting_for_description)
@router.message(Command("cancel"), CreateTestFSM.waiting_for_time_limit)
@router.message(Command("cancel"), CreateTestFSM.waiting_for_test_id)
@router.message(Command("cancel"), CreateTestFSM.waiting_for_questions_block)
async def cancel_create_test(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Test yaratish bekor qilindi.")


@router.message(CreateTestFSM.waiting_for_title)
async def create_test_title(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu amal faqat admin uchun.")
        await state.clear()
        return

    title = (message.text or "").strip()
    if len(title) < 3:
        await message.answer("Title juda qisqa. Kamida 3 ta belgi kiriting:")
        return

    await state.update_data(title=title)
    await state.set_state(CreateTestFSM.waiting_for_description)
    await message.answer("Test tavsifini yuboring (Description):")


@router.message(CreateTestFSM.waiting_for_description)
async def create_test_description(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu amal faqat admin uchun.")
        await state.clear()
        return

    description = (message.text or "").strip()
    if len(description) < 3:
        await message.answer("Description juda qisqa. Qayta yuboring:")
        return

    await state.update_data(description=description)
    await state.set_state(CreateTestFSM.waiting_for_time_limit)
    await message.answer("Vaqt limitini daqiqada yuboring (masalan: 20):")


@router.message(CreateTestFSM.waiting_for_time_limit)
async def create_test_time_limit(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu amal faqat admin uchun.")
        await state.clear()
        return

    raw_value = (message.text or "").strip()
    if not raw_value.isdigit():
        await message.answer("Faqat son kiriting. Masalan: 30")
        return

    time_limit = int(raw_value)
    if not (1 <= time_limit <= 600):
        await message.answer("Vaqt limiti 1 dan 600 daqiqagacha bo'lishi kerak.")
        return

    data = await state.get_data()
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()

    async with get_db() as db:
        cursor = await db.execute(
            """
            INSERT INTO tests (title, description, time_limit_minutes, is_active)
            VALUES (?, ?, ?, 1)
            """,
            (title, description, time_limit),
        )
        test_id = cursor.lastrowid
        await cursor.close()

    await state.clear()
    await message.answer(
        "✅ Test muvaffaqiyatli yaratildi.\n"
        f"ID: <b>{test_id}</b>\n"
        f"Title: <b>{title}</b>\n"
        f"Time limit: <b>{time_limit}</b> min",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(is_admin=True),
    )
    await message.answer(
        "Endi savol qo'shish uchun ⚙️ Admin Panel -> 📥 Import Questions ni tanlang."
    )


@router.message(CreateTestFSM.waiting_for_test_id)
async def add_questions_pick_test(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu amal faqat admin uchun.")
        await state.clear()
        return

    raw_id = (message.text or "").strip()
    if not raw_id.isdigit():
        await message.answer("Test ID faqat son bo'lishi kerak. Masalan: 2")
        return

    test_id = int(raw_id)
    async with get_db() as db:
        cursor = await db.execute("SELECT id, title FROM tests WHERE id = ?", (test_id,))
        row = await cursor.fetchone()
        await cursor.close()

    if not row:
        await message.answer("Bunday test topilmadi. Qayta ID yuboring.")
        return

    await state.update_data(test_id=test_id, test_title=row["title"])
    await state.set_state(CreateTestFSM.waiting_for_questions_block)
    await message.answer(
        "Savollar blokini yuboring. Har bir savol quyidagi formatda bo'lsin:\n\n"
        "Q: What is Python?\n"
        "A) Snake\n"
        "B) Language\n"
        "C) Car\n"
        "D) Book\n"
        "Correct: B\n\n"
        "Bir nechta savol yuborsangiz, bloklar orasida bitta bo'sh qator qoldiring."
    )


@router.message(CreateTestFSM.waiting_for_questions_block)
async def add_questions_import_block(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    if not is_admin(message.from_user.id):
        await message.answer("Bu amal faqat admin uchun.")
        await state.clear()
        return

    block = (message.text or "").strip()
    parsed_questions = parse_questions_block(block)
    if not parsed_questions:
        await message.answer(
            "Format noto'g'ri yoki savol topilmadi.\n"
            "Namuna:\n"
            "Q: What is Python?\n"
            "A) Snake\n"
            "B) Language\n"
            "C) Car\n"
            "D) Book\n"
            "Correct: B"
        )
        return

    data = await state.get_data()
    test_id = int(data.get("test_id", 0))
    test_title = str(data.get("test_title", "Unknown Test"))

    async with get_db() as db:
        for question in parsed_questions:
            await db.execute(
                """
                INSERT INTO questions (
                    test_id,
                    question_text,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    correct_option
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    test_id,
                    question["question_text"],
                    question["option_a"],
                    question["option_b"],
                    question["option_c"],
                    question["option_d"],
                    question["correct_option"],
                ),
            )

    await state.clear()
    await message.answer(
        "✅ Savollar import qilindi.\n"
        f"Test: <b>{test_title}</b>\n"
        f"Qo'shilgan savollar soni: <b>{len(parsed_questions)}</b>",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(is_admin=True),
    )
