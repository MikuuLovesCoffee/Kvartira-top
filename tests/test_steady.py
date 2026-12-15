"""Dead connections and late taps."""
import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import AnswerCallbackQuery, CopyMessage, GetUpdates, SendMessage

from kvr.steady import POLL, TIMEOUT, Steady, session

SEND, ANSWER = SendMessage(chat_id=1, text="x"), AnswerCallbackQuery(callback_query_id="1")


def run(method, *results):
    results, asked = list(results), []

    async def make(bot, m):
        asked.append(m)
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    try:
        return asyncio.run(Steady()(make, None, method)), len(asked)
    except Exception as e:
        return type(e), len(asked)


def test_lost_request_is_sent_again_once():
    dead = lambda: TelegramNetworkError(method=SEND, message="timeout")
    assert run(SEND, dead(), "ok") == ("ok", 2) and run(SEND, dead(), dead()) == (TelegramNetworkError, 2)
    assert run(CopyMessage(chat_id=1, from_chat_id=1, message_id=1), dead()) == (TelegramNetworkError, 1)
    assert run(GetUpdates(), dead()) == (TelegramNetworkError, 1)


def test_late_tap_still_works():
    old = lambda m: TelegramBadRequest(method=m, message="Bad Request: query is too old and response timeout expired or query ID is invalid")
    assert run(ANSWER, old(ANSWER)) == (True, 1)
    assert run(ANSWER, TelegramNetworkError(method=ANSWER, message="timeout"), old(ANSWER)) == (True, 2)
    assert run(SEND, TelegramBadRequest(method=SEND, message="chat not found")) == (TelegramBadRequest, 1)


def test_the_bot_is_never_deaf_for_long():
    assert session().timeout + POLL <= 15 and TIMEOUT >= 5


@pytest.mark.parametrize("name", ["Steady"])
def test_middleware_is_on(name):
    assert name in [type(m).__name__ for m in session().middleware._middlewares]
