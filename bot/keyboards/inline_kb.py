from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


PAGE_SIZE = 5


def tests_list_keyboard(tests: list[dict], page: int, total_count: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for test_item in tests:
        builder.row(
            InlineKeyboardButton(
                text=f"📝 {test_item['title']}",
                callback_data=f"start_test:{test_item['id']}",
            )
        )

    total_pages = max((total_count + PAGE_SIZE - 1) // PAGE_SIZE, 1)

    nav_buttons: list[InlineKeyboardButton] = []
    if page > 1:
        nav_buttons.append(
            InlineKeyboardButton(text="⬅️ Prev", callback_data=f"tests_page:{page - 1}")
        )
    if page < total_pages:
        nav_buttons.append(
            InlineKeyboardButton(text="Next ➡️", callback_data=f"tests_page:{page + 1}")
        )

    if nav_buttons:
        builder.row(*nav_buttons)

    return builder.as_markup()


def question_options_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for option in ["A", "B", "C", "D"]:
        builder.button(text=option, callback_data=f"ans:{option}")
    builder.adjust(2, 2)
    return builder.as_markup()


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ New Test", callback_data="admin:add_test"),
    )
    builder.row(
        InlineKeyboardButton(text="📥 Import Questions", callback_data="admin:add_questions"),
    )
    return builder.as_markup()


def leaderboard_keyboard(page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    nav_buttons: list[InlineKeyboardButton] = []

    if page > 1:
        nav_buttons.append(
            InlineKeyboardButton(text="⬅️ Prev", callback_data=f"leaderboard_page:{page - 1}")
        )
    if page < total_pages:
        nav_buttons.append(
            InlineKeyboardButton(text="Next ➡️", callback_data=f"leaderboard_page:{page + 1}")
        )

    if nav_buttons:
        builder.row(*nav_buttons)

    return builder.as_markup()
