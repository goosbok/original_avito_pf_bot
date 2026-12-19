import asyncio
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

if "handlers" not in sys.modules:
    package = types.ModuleType("handlers")
    package.__path__ = [str(Path(__file__).parent.parent.parent / "handlers")]
    package.__package__ = "handlers"
    sys.modules["handlers"] = package

from handlers import admin_orders


def _state():
    return SimpleNamespace(
        finish=AsyncMock(),
        set_state=AsyncMock(),
    )


async def test_gsheets_prompts_for_period_with_three_day_default(monkeypatch):
    state = _state()
    message = SimpleNamespace(
        answer=AsyncMock(),
        delete=AsyncMock(),
    )
    call = SimpleNamespace(message=message)

    await admin_orders.gsheets(call, state)

    state.finish.assert_awaited_once()
    state.set_state.assert_awaited_once_with(admin_orders.GSheetsExport.days)
    keyboard = message.answer.call_args.kwargs["reply_markup"]
    assert "0 — за все время" in message.answer.call_args.args[0]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert any(
        button.text == "Последние 3 дня"
        and button.callback_data == "gsheets_days_default"
        for button in buttons
    )


async def test_gsheets_default_exports_three_days(monkeypatch):
    state = _state()
    message = SimpleNamespace(
        chat=SimpleNamespace(id=123),
        delete=AsyncMock(),
    )
    call = SimpleNamespace(message=message)
    generate = AsyncMock()
    monkeypatch.setattr(admin_orders, "_generate_gsheets_report", generate)

    await admin_orders.gsheets_default(call, state)

    state.finish.assert_awaited_once()
    generate.assert_awaited_once_with(123, days=3)


async def test_gsheets_custom_days_accepts_positive_integer(monkeypatch):
    state = _state()
    message = SimpleNamespace(text="7", chat=SimpleNamespace(id=123))
    generate = AsyncMock()
    monkeypatch.setattr(admin_orders, "_generate_gsheets_report", generate)

    await admin_orders.gsheets_custom_days(message, state)

    state.finish.assert_awaited_once()
    generate.assert_awaited_once_with(123, days=7)


async def test_gsheets_custom_days_zero_exports_all_time(monkeypatch):
    state = _state()
    message = SimpleNamespace(text="0", chat=SimpleNamespace(id=123))
    generate = AsyncMock()
    monkeypatch.setattr(admin_orders, "_generate_gsheets_report", generate)

    await admin_orders.gsheets_custom_days(message, state)

    state.finish.assert_awaited_once()
    generate.assert_awaited_once_with(123, days=None)


async def test_gsheets_custom_days_rejects_invalid_period(monkeypatch):
    state = _state()
    message = SimpleNamespace(
        text="-1",
        chat=SimpleNamespace(id=123),
        answer=AsyncMock(),
    )
    generate = AsyncMock()
    monkeypatch.setattr(admin_orders, "_generate_gsheets_report", generate)

    await admin_orders.gsheets_custom_days(message, state)

    state.finish.assert_not_awaited()
    generate.assert_not_awaited()
    message.answer.assert_awaited_once()


async def test_gsheets_generation_does_not_block_event_loop(monkeypatch):
    progress_message = SimpleNamespace(message_id=10)
    result_message = SimpleNamespace(message_id=11)
    bot = SimpleNamespace(
        send_message=AsyncMock(side_effect=[progress_message, result_message]),
        send_sticker=AsyncMock(),
        delete_message=AsyncMock(),
    )
    monkeypatch.setattr(admin_orders, "bot", bot)
    monkeypatch.setattr(admin_orders, "get_setting", lambda _name: None)

    def blocking_create_sheet(days):
        assert days == 3
        time.sleep(0.3)
        return "https://example.test/sheet"

    monkeypatch.setattr(
        "utils.googlesheets.create_sheet", blocking_create_sheet
    )

    ticks = []

    async def ticker():
        for _ in range(10):
            ticks.append(time.monotonic())
            await asyncio.sleep(0.03)

    await asyncio.gather(
        ticker(),
        admin_orders._generate_gsheets_report(chat_id=123, days=3),
    )

    gaps = [later - earlier for earlier, later in zip(ticks, ticks[1:])]
    assert max(gaps) < 0.15, f"event loop was blocked: gaps={gaps}"
    assert "3 дня" in bot.send_message.call_args.kwargs["text"]


async def test_gsheets_all_time_generation_calls_unfiltered_export(monkeypatch):
    progress_message = SimpleNamespace(message_id=10)
    result_message = SimpleNamespace(message_id=11)
    bot = SimpleNamespace(
        send_message=AsyncMock(side_effect=[progress_message, result_message]),
        send_sticker=AsyncMock(),
        delete_message=AsyncMock(),
    )
    create_sheet = MagicMock(return_value="https://example.test/sheet")
    monkeypatch.setattr(admin_orders, "bot", bot)
    monkeypatch.setattr(admin_orders, "get_setting", lambda _name: None)
    monkeypatch.setattr("utils.googlesheets.create_sheet", create_sheet)

    await admin_orders._generate_gsheets_report(chat_id=123, days=None)

    create_sheet.assert_called_once_with(None)
    assert "Период: все время." in bot.send_message.call_args.kwargs["text"]
