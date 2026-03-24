from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu_keyboard(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows: list[list[KeyboardButton]] = [
        [KeyboardButton(text="🧪 Tests")],
        [KeyboardButton(text="📊 Mening Natijalarim")],
    ]

    if is_admin:
        rows.append([KeyboardButton(text="🏆 Umumiy Natijalar")])
        rows.append([KeyboardButton(text="⚙️ Admin Panel")])

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder="Menu orqali amal tanlang",
    )
