from aiogram.fsm.state import State, StatesGroup


class ClientState(StatesGroup):
    sending_log_file = State()
    sending_csv_file = State()
    connecting_to_log_stream = State()