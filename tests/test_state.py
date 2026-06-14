from __future__ import annotations

from workboard_bot.state import WorkboardState


def test_dashboard_message_is_saved_and_loaded(tmp_path) -> None:
    state = WorkboardState(tmp_path / "state.sqlite3")

    state.save_dashboard(channel_id=123, message_id=456)
    saved = state.load_dashboard()

    assert saved is not None
    assert saved.channel_id == 123
    assert saved.message_id == 456


def test_dashboard_message_is_replaced(tmp_path) -> None:
    state = WorkboardState(tmp_path / "state.sqlite3")

    state.save_dashboard(channel_id=123, message_id=456)
    state.save_dashboard(channel_id=789, message_id=111)
    saved = state.load_dashboard()

    assert saved is not None
    assert saved.channel_id == 789
    assert saved.message_id == 111

