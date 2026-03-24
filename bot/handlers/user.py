import logging
import os
from html import escape
from typing import Any, Sequence

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, Message
from dotenv import load_dotenv

try:
    from bot.database.db import get_db
    from bot.keyboards.inline_kb import (
        PAGE_SIZE,
        leaderboard_keyboard,
        question_options_keyboard,
        tests_list_keyboard,
    )
    from bot.keyboards.reply_kb import main_menu_keyboard
    from bot.states.fsm import TakingTest
except ModuleNotFoundError:
    # Fallback for direct run from inside bot/ directory.
    from database.db import get_db
    from keyboards.inline_kb import (
        PAGE_SIZE,
        leaderboard_keyboard,
        question_options_keyboard,
        tests_list_keyboard,
    )
    from keyboards.reply_kb import main_menu_keyboard
    from states.fsm import TakingTest


load_dotenv()
logger = logging.getLogger(__name__)
router = Router(name="user")


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    """Register user on first start and greet."""
    if not message.from_user:
        await message.answer("User ma'lumoti topilmadi.")
        return

    await ensure_user(
        telegram_id=message.from_user.id,
        full_name=(message.from_user.full_name or "Unknown User").strip(),
        username=message.from_user.username,
    )

    admin_ids = get_admin_ids()
    await message.answer(
        "Assalomu alaykum. Siz test botda ro'yxatdan o'tdingiz.\n"
        "Menu tugmalaridan foydalaning.",
        reply_markup=main_menu_keyboard(is_admin=message.from_user.id in admin_ids),
    )


async def ensure_user(telegram_id: int, full_name: str, username: str | None) -> None:
    """Insert or update user record."""
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO users (telegram_id, full_name, username)
            VALUES (?, ?, ?)
            ON CONFLICT(telegram_id)
            DO UPDATE SET
                full_name = excluded.full_name,
                username = excluded.username
            """,
            (telegram_id, full_name, username),
        )


async def get_active_tests_page(page: int, page_size: int = PAGE_SIZE) -> tuple[list[dict[str, Any]], int]:
    """Return paginated active tests and total active count."""
    offset = (page - 1) * page_size

    async with get_db() as db:
        count_cursor = await db.execute("SELECT COUNT(*) AS cnt FROM tests WHERE is_active = 1")
        count_row = await count_cursor.fetchone()
        await count_cursor.close()
        total_count = int(count_row["cnt"]) if count_row else 0

        tests_cursor = await db.execute(
            """
            SELECT id, title
            FROM tests
            WHERE is_active = 1
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (page_size, offset),
        )
        test_rows = await tests_cursor.fetchall()
        await tests_cursor.close()

    tests = [{"id": row["id"], "title": row["title"]} for row in test_rows]
    return tests, total_count


def build_tests_text(page: int, total_count: int) -> str:
    total_pages = max((total_count + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    return (
        "🧪 <b>Available Tests</b>\n"
        f"Page: {page}/{total_pages}\n"
        "Kerakli testni tanlang."
    )


@router.message(Command("tests"))
async def cmd_tests(message: Message) -> None:
    await show_tests_list(message)


@router.message(F.text == "🧪 Tests")
async def tests_button(message: Message) -> None:
    await show_tests_list(message)


@router.message(Command("my_results"))
async def cmd_my_results(message: Message) -> None:
    await show_my_results(message)


@router.message(F.text == "📊 Mening Natijalarim")
async def my_results_button(message: Message) -> None:
    await show_my_results(message)


async def show_my_results(message: Message) -> None:
    """Show only the current user's saved test results."""
    if not message.from_user:
        await message.answer("User ma'lumoti topilmadi.")
        return

    await ensure_user(
        telegram_id=message.from_user.id,
        full_name=(message.from_user.full_name or "Unknown User").strip(),
        username=message.from_user.username,
    )

    async with get_db() as db:
        summary_cursor = await db.execute(
            """
            SELECT
                COUNT(r.id) AS tests_taken,
                COALESCE(SUM(r.score), 0) AS total_score,
                COALESCE(SUM(r.total_questions), 0) AS total_questions
            FROM results r
            JOIN users u ON u.id = r.user_id
            WHERE u.telegram_id = ?
            """,
            (message.from_user.id,),
        )
        summary_row = await summary_cursor.fetchone()
        await summary_cursor.close()

        cursor = await db.execute(
            """
            SELECT
                t.title,
                r.score,
                r.total_questions,
                r.completed_at
            FROM results r
            JOIN users u ON u.id = r.user_id
            JOIN tests t ON t.id = r.test_id
            WHERE u.telegram_id = ?
            ORDER BY r.completed_at DESC
            LIMIT 20
            """,
            (message.from_user.id,),
        )
        rows = await cursor.fetchall()
        await cursor.close()

    if not rows:
        await message.answer("Sizda hali test natijalari mavjud emas.")
        return

    tests_taken = int(summary_row["tests_taken"]) if summary_row else 0
    total_score = int(summary_row["total_score"]) if summary_row else 0
    total_questions = int(summary_row["total_questions"]) if summary_row else 0
    avg_percent = round((total_score / total_questions) * 100, 2) if total_questions else 0.0

    lines = [
        "📊 <b>Mening Natijalarim</b>",
        f"Jami testlar: <b>{tests_taken}</b>",
        f"Jami ball: <b>{total_score}/{total_questions}</b>",
        f"O'rtacha natija: <b>{avg_percent}%</b>",
        "",
    ]
    for i, row in enumerate(rows, start=1):
        title = escape(row["title"] or "Unknown test")
        score = int(row["score"])
        total_questions = int(row["total_questions"])
        percent = round((score / total_questions) * 100, 2) if total_questions else 0.0
        completed_at = row["completed_at"]
        lines.append(
            f"{i}. <b>{title}</b> - {score}/{total_questions} ({percent}%)\n"
            f"🕒 {escape(str(completed_at))}"
        )

    await message.answer("\n".join(lines), parse_mode="HTML")


async def show_tests_list(message: Message) -> None:
    """Show active tests with pagination."""
    if not message.from_user:
        await message.answer("User ma'lumoti topilmadi.")
        return

    await ensure_user(
        telegram_id=message.from_user.id,
        full_name=(message.from_user.full_name or "Unknown User").strip(),
        username=message.from_user.username,
    )

    page = 1
    tests, total_count = await get_active_tests_page(page)
    if total_count == 0:
        await message.answer("Hozircha faol testlar mavjud emas.")
        return

    await message.answer(
        build_tests_text(page=page, total_count=total_count),
        parse_mode="HTML",
        reply_markup=tests_list_keyboard(tests=tests, page=page, total_count=total_count),
    )


@router.message(Command("leaderboard"))
async def cmd_leaderboard(message: Message) -> None:
    await show_leaderboard_page(message, page=1)


@router.message(F.text == "🏆 Umumiy Natijalar")
async def leaderboard_button(message: Message) -> None:
    await show_leaderboard_page(message, page=1)


LEADERBOARD_PAGE_SIZE = 10


async def get_leaderboard_page(page: int) -> tuple[list[Any], int]:
    offset = (page - 1) * LEADERBOARD_PAGE_SIZE

    async with get_db() as db:
        count_cursor = await db.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM (
                SELECT u.id
                FROM results r
                JOIN users u ON u.id = r.user_id
                GROUP BY u.id
            ) t
            """
        )
        count_row = await count_cursor.fetchone()
        await count_cursor.close()
        total_count = int(count_row["cnt"]) if count_row else 0

        cursor = await db.execute(
            """
            SELECT
                u.full_name,
                u.username,
                u.telegram_id,
                COUNT(r.id) AS tests_taken,
                COALESCE(SUM(r.score), 0) AS total_score,
                COALESCE(SUM(r.total_questions), 0) AS total_questions
            FROM results r
            JOIN users u ON u.id = r.user_id
            GROUP BY u.id
            ORDER BY total_score DESC, total_questions DESC, tests_taken DESC
            LIMIT ? OFFSET ?
            """
            ,
            (LEADERBOARD_PAGE_SIZE, offset),
        )
        rows = await cursor.fetchall()
        await cursor.close()

    return rows, total_count


def build_leaderboard_text(rows: list[Any], page: int, total_count: int) -> str:
    total_pages = max((total_count + LEADERBOARD_PAGE_SIZE - 1) // LEADERBOARD_PAGE_SIZE, 1)
    lines = [f"🏆 <b>Umumiy Natijalar</b>\nPage: {page}/{total_pages}"]

    for local_index, row in enumerate(rows, start=1):
        global_rank = (page - 1) * LEADERBOARD_PAGE_SIZE + local_index
        medal = ""
        if global_rank == 1:
            medal = "🥇 "
        elif global_rank == 2:
            medal = "🥈 "
        elif global_rank == 3:
            medal = "🥉 "

        full_name = escape(row["full_name"] or "Unknown")
        username = f"@{row['username']}" if row["username"] else "@no_username"
        total_score = int(row["total_score"])
        total_questions = int(row["total_questions"])
        tests_taken = int(row["tests_taken"])
        percent = round((total_score / total_questions) * 100, 2) if total_questions else 0.0

        lines.append(
            f"{medal}{global_rank}. <b>{full_name}</b> ({escape(username)}) - "
            f"{total_score}/{total_questions} ({percent}%) | tests: {tests_taken}"
        )

    return "\n".join(lines)


async def show_leaderboard_page(message: Message, page: int) -> None:
    """Show paginated leaderboard from message context."""
    rows, total_count = await get_leaderboard_page(page)

    if total_count == 0:
        await message.answer("Hozircha umumiy natijalar mavjud emas.")
        return

    total_pages = max((total_count + LEADERBOARD_PAGE_SIZE - 1) // LEADERBOARD_PAGE_SIZE, 1)
    await message.answer(
        build_leaderboard_text(rows=rows, page=page, total_count=total_count),
        parse_mode="HTML",
        reply_markup=leaderboard_keyboard(page=page, total_pages=total_pages),
    )


@router.callback_query(lambda c: c.data and c.data.startswith("leaderboard_page:"))
async def leaderboard_page_callback(callback: CallbackQuery) -> None:
    if not callback.data or not callback.message:
        return

    try:
        page = int(callback.data.split(":", maxsplit=1)[1])
    except (IndexError, ValueError):
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return

    if page < 1:
        page = 1

    rows, total_count = await get_leaderboard_page(page)
    if total_count == 0:
        await callback.message.edit_text("Hozircha umumiy natijalar mavjud emas.")
        await callback.answer()
        return

    total_pages = max((total_count + LEADERBOARD_PAGE_SIZE - 1) // LEADERBOARD_PAGE_SIZE, 1)
    await callback.message.edit_text(
        build_leaderboard_text(rows=rows, page=page, total_count=total_count),
        parse_mode="HTML",
        reply_markup=leaderboard_keyboard(page=page, total_pages=total_pages),
    )
    await callback.answer()


@router.callback_query(lambda c: c.data and c.data.startswith("tests_page:"))
async def tests_page_callback(callback: CallbackQuery) -> None:
    """Change tests page in inline list."""
    if not callback.data or not callback.message:
        return

    try:
        page = int(callback.data.split(":", maxsplit=1)[1])
    except (IndexError, ValueError):
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return

    if page < 1:
        page = 1

    tests, total_count = await get_active_tests_page(page)
    if total_count == 0:
        await callback.message.edit_text("Hozircha faol testlar mavjud emas.")
        await callback.answer()
        return

    await callback.message.edit_text(
        build_tests_text(page=page, total_count=total_count),
        parse_mode="HTML",
        reply_markup=tests_list_keyboard(tests=tests, page=page, total_count=total_count),
    )
    await callback.answer()


async def load_test_questions(test_id: int) -> list[dict[str, Any]]:
    """Load all questions for a test."""
    async with get_db() as db:
        cursor = await db.execute(
            """
            SELECT id, question_text, option_a, option_b, option_c, option_d, correct_option
            FROM questions
            WHERE test_id = ?
            ORDER BY id ASC
            """,
            (test_id,),
        )
        rows = await cursor.fetchall()
        await cursor.close()

    return [
        {
            "id": row["id"],
            "question_text": row["question_text"],
            "option_a": row["option_a"],
            "option_b": row["option_b"],
            "option_c": row["option_c"],
            "option_d": row["option_d"],
            "correct_option": row["correct_option"],
        }
        for row in rows
    ]


async def get_test_title(test_id: int) -> str | None:
    async with get_db() as db:
        cursor = await db.execute("SELECT title FROM tests WHERE id = ?", (test_id,))
        row = await cursor.fetchone()
        await cursor.close()
    return row["title"] if row else None


async def user_completed_test(telegram_id: int, test_id: int) -> bool:
    """Check whether user has already completed this test."""
    async with get_db() as db:
        cursor = await db.execute(
            """
            SELECT 1
            FROM results r
            JOIN users u ON u.id = r.user_id
            WHERE u.telegram_id = ? AND r.test_id = ?
            """,
            (telegram_id, test_id),
        )
        exists = await cursor.fetchone()
        await cursor.close()
    return bool(exists)


def build_question_text(question: dict[str, Any], current_index: int, total_questions: int) -> str:
    return (
        f"❓ <b>Question {current_index}/{total_questions}</b>\n\n"
        f"{escape(question['question_text'])}\n\n"
        f"A) {escape(question['option_a'])}\n"
        f"B) {escape(question['option_b'])}\n"
        f"C) {escape(question['option_c'])}\n"
        f"D) {escape(question['option_d'])}"
    )


@router.callback_query(lambda c: c.data and c.data.startswith("start_test:"))
async def start_test_callback(callback: CallbackQuery, state: FSMContext) -> None:
    """Start selected test and show first question."""
    if not callback.data or not callback.from_user or not callback.message:
        return

    try:
        test_id = int(callback.data.split(":", maxsplit=1)[1])
    except (IndexError, ValueError):
        await callback.answer("Noto'g'ri test", show_alert=True)
        return

    await ensure_user(
        telegram_id=callback.from_user.id,
        full_name=(callback.from_user.full_name or "Unknown User").strip(),
        username=callback.from_user.username,
    )

    questions = await load_test_questions(test_id)
    if not questions:
        await callback.answer("Bu testda savollar yo'q.", show_alert=True)
        return

    test_title = await get_test_title(test_id)
    if not test_title:
        await callback.answer("Test topilmadi.", show_alert=True)
        return

    await state.set_state(TakingTest.in_progress)
    await state.update_data(
        test_id=test_id,
        test_title=test_title,
        current_index=0,
        score=0,
        total_questions=len(questions),
        questions=questions,
    )

    first_question = questions[0]
    await callback.message.edit_text(
        build_question_text(first_question, current_index=1, total_questions=len(questions)),
        parse_mode="HTML",
        reply_markup=question_options_keyboard(),
    )
    await callback.answer()


@router.callback_query(TakingTest.in_progress, lambda c: c.data and c.data.startswith("ans:"))
async def answer_question_callback(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """Process one answer and continue until test finishes."""
    if not callback.data or not callback.from_user or not callback.message:
        return

    answer = callback.data.split(":", maxsplit=1)[1].upper()
    if answer not in {"A", "B", "C", "D"}:
        await callback.answer("Noto'g'ri variant", show_alert=True)
        return

    data = await state.get_data()
    questions = data.get("questions", [])
    current_index = int(data.get("current_index", 0))
    score = int(data.get("score", 0))
    total_questions = int(data.get("total_questions", len(questions)))
    test_id = int(data.get("test_id", 0))

    if not questions or current_index >= len(questions):
        await state.clear()
        await callback.answer("Test holati tugagan.", show_alert=True)
        return

    current_question = questions[current_index]
    if answer == current_question["correct_option"]:
        score += 1

    next_index = current_index + 1
    await state.update_data(current_index=next_index, score=score)

    if next_index < len(questions):
        next_question = questions[next_index]
        await callback.message.edit_text(
            build_question_text(
                next_question,
                current_index=next_index + 1,
                total_questions=total_questions,
            ),
            parse_mode="HTML",
            reply_markup=question_options_keyboard(),
        )
        await callback.answer()
        return

    percentage = round((score / total_questions) * 100, 2) if total_questions else 0.0
    saved = await complete_test_and_notify_admins(
        bot=bot,
        telegram_id=callback.from_user.id,
        test_id=test_id,
        score=score,
        total_questions=total_questions,
    )

    if not saved:
        await callback.message.edit_text(
            "Natijani saqlashda muammo bo'ldi yoki test allaqachon yakunlangan.",
        )
        await state.clear()
        await callback.answer()
        return

    test_title = data.get("test_title", "Unknown Test")
    await callback.message.edit_text(
        "🏁 <b>Test yakunlandi!</b>\n"
        f"📝 <b>Test:</b> {escape(str(test_title))}\n"
        f"✅ <b>Score:</b> {score}/{total_questions}\n"
        f"📈 <b>Result:</b> {percentage}%",
        parse_mode="HTML",
    )
    await state.clear()
    await callback.answer("Test yakunlandi")


def get_admin_ids() -> list[int]:
    """Return admin IDs parsed from ADMIN_IDS environment variable."""
    raw_ids = os.getenv("ADMIN_IDS", "")
    admin_ids: list[int] = []

    for raw_id in raw_ids.split(","):
        cleaned = raw_id.strip()
        if not cleaned:
            continue
        try:
            admin_ids.append(int(cleaned))
        except ValueError:
            logger.warning("Invalid ADMIN_IDS value ignored: %s", cleaned)

    return admin_ids


def _build_admin_result_message(
    full_name: str,
    username: str | None,
    telegram_id: int,
    test_title: str,
    score: int,
    total_questions: int,
) -> str:
    percentage = round((score / total_questions) * 100, 2) if total_questions else 0.0
    username_for_message = f"@{username}" if username else "@no_username"
    safe_full_name = escape(full_name)
    safe_username = escape(username_for_message)
    safe_test_title = escape(test_title)

    return (
        "\U0001f4ca <b>New Test Result!</b>\n"
        f"\U0001f464 <b>User:</b> {safe_full_name} ({safe_username} | ID: {telegram_id})\n"
        f"\U0001f4dd <b>Test:</b> {safe_test_title}\n"
        f"\u2705 <b>Score:</b> {score}/{total_questions} ({percentage}%)"
    )


async def _notify_admins(
    bot: Bot,
    admin_ids: Sequence[int],
    message_text: str,
) -> None:
    """Send result message to each admin and skip if message fails for one admin."""
    for admin_id in admin_ids:
        try:
            await bot.send_message(admin_id, message_text, parse_mode="HTML")
        except TelegramForbiddenError:
            logger.warning("Cannot notify admin %s: bot was blocked or no permission.", admin_id)
        except TelegramBadRequest as exc:
            logger.warning("Cannot notify admin %s due to bad request: %s", admin_id, exc)
        except Exception:
            logger.exception("Unexpected error while notifying admin %s", admin_id)


async def complete_test_and_notify_admins(
    bot: Bot,
    telegram_id: int,
    test_id: int,
    score: int,
    total_questions: int,
) -> bool:
    """Save a finished test result and notify admins about it.

    Returns:
        True if result was saved and processing succeeded.
        False if user or test does not exist.
    """
    async with get_db() as db:
        user_cursor = await db.execute(
            """
            SELECT id, telegram_id, full_name, username
            FROM users
            WHERE telegram_id = ?
            """,
            (telegram_id,),
        )
        user_row = await user_cursor.fetchone()
        await user_cursor.close()

        if not user_row:
            logger.warning("Result not saved. User %s not found.", telegram_id)
            return False

        test_cursor = await db.execute(
            """
            SELECT id, title
            FROM tests
            WHERE id = ?
            """,
            (test_id,),
        )
        test_row = await test_cursor.fetchone()
        await test_cursor.close()

        if not test_row:
            logger.warning("Result not saved. Test %s not found.", test_id)
            return False

        await db.execute(
            """
            INSERT INTO results (user_id, test_id, score, total_questions)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, test_id)
            DO UPDATE SET
                score = excluded.score,
                total_questions = excluded.total_questions,
                completed_at = datetime('now')
            """,
            (user_row["id"], test_id, score, total_questions),
        )

    admin_ids = get_admin_ids()
    if not admin_ids:
        logger.info("No ADMIN_IDS configured, skipping admin result notification.")
        return True

    message_text = _build_admin_result_message(
        full_name=user_row["full_name"],
        username=user_row["username"],
        telegram_id=user_row["telegram_id"],
        test_title=test_row["title"],
        score=score,
        total_questions=total_questions,
    )
    await _notify_admins(bot=bot, admin_ids=admin_ids, message_text=message_text)
    return True
