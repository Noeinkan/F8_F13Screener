"""Chat commands: who may send them, how they are read, what they run."""
import threading

import pytest

from src.core import telegram_commands as tc
from src.core.telegram_commands import TelegramCommandHandler, parse_command

CHANNEL = "-100111"
OWNER = "222"


@pytest.fixture
def handler(monkeypatch):
    runs = []

    def _runner(path):
        runs.append(path.name)
        return 0, "Screener: stato inviato\nResent to webhook, telegram"

    h = TelegramCommandHandler(
        bot_token="x",
        chat_id=CHANNEL,
        pause_event=threading.Event(),
        check_now_event=threading.Event(),
        command_chat_ids=[OWNER],
        script_runner=_runner,
        run_in_thread=False,
    )
    h.replies = []
    h.runs = runs
    monkeypatch.setattr(h, "_reply", lambda text, chat_id=None: h.replies.append((chat_id, text)))
    return h


def _say(h, text, chat=OWNER):
    h._dispatch({"message": {"chat": {"id": int(chat)}, "text": text}})


@pytest.mark.parametrize(
    "text, expected",
    [
        ("/refresh", "/refresh"),
        ("/Refresh@noein_alpha_alerts_bot", "/refresh"),
        ("refresh", "/refresh"),
        ("Aggiorna per favore", "/refresh"),
        ("rescan", "/rescan"),
        ("rianalizza", "/rescan"),
        ("/start", "/start"),
        ("start", None),  # a bare word must not resume or pause polling
        ("stop", None),
        ("can you refresh", None),  # only the first word counts
        ("", None),
    ],
)
def test_parse_command(text, expected):
    assert parse_command(text) == expected


def test_refresh_from_the_owner_runs_the_script_and_answers_there(handler):
    _say(handler, "refresh")
    assert handler.runs == ["chat-refresh.sh"]
    assert [chat for chat, _ in handler.replies] == [OWNER, OWNER]
    assert "fatto" in handler.replies[-1][1]
    assert "Resent to webhook" in handler.replies[-1][1]


def test_rescan_also_wakes_the_sec_poller(handler):
    _say(handler, "/rescan")
    assert handler.runs == ["chat-rescan.sh"]
    assert handler.check_now_event.is_set()


def test_rescan_while_paused_does_not_force_a_sec_pass(handler):
    handler.pause_event.set()
    _say(handler, "/rescan")
    assert not handler.check_now_event.is_set()
    assert handler.runs == ["chat-rescan.sh"]


def test_a_stranger_is_ignored(handler):
    _say(handler, "refresh", chat="999")
    assert handler.runs == [] and handler.replies == []


def test_a_running_action_is_not_started_twice(handler):
    handler._busy["/refresh"].acquire()
    _say(handler, "refresh")
    assert handler.runs == []
    assert "già in corso" in handler.replies[0][1]


def test_a_failed_script_is_reported_and_the_lock_released(handler):
    handler.script_runner = lambda path: (1, "alpha-flow: container missing <x>")
    _say(handler, "refresh")
    assert "errori" in handler.replies[-1][1]
    assert "&lt;x&gt;" in handler.replies[-1][1]  # output is escaped for parse_mode=HTML
    assert not handler._busy["/refresh"].locked()


def test_both_action_scripts_ship_with_the_repo():
    for path in tc.ACTION_SCRIPTS.values():
        assert path.exists(), path


def test_command_chat_ids_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("TELEGRAM_COMMAND_CHAT_IDS", " 222, 333 ,")
    assert tc.command_chat_ids_from_env() == ["222", "333"]
