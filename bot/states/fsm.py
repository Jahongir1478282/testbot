from aiogram.fsm.state import State, StatesGroup


class TakingTest(StatesGroup):
    in_progress = State()


class CreateTestFSM(StatesGroup):
    waiting_for_title = State()
    waiting_for_description = State()
    waiting_for_time_limit = State()
    waiting_for_test_id = State()
    waiting_for_questions_block = State()
