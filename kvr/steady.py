"""Keep the bot answering when a connection to Telegram quietly dies.

Such a connection gives no error, only silence, so waiting times are short and a lost request is sent once more."""
import logging

from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError

log = logging.getLogger("steady")
TIMEOUT = 10       # seconds for one request
POLL = 5           # seconds Telegram may hold the "any news?" request; a dead one is dropped after TIMEOUT + POLL
ONCE = {"GetUpdates", "CopyMessage"}  # the first is repeated anyway, the second must not reach people twice


class Steady(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        name = type(method).__name__
        try:
            try:
                return await make_request(bot, method)
            except TelegramNetworkError:
                if name in ONCE:
                    raise
                log.warning("sent again: %s", name)
                return await make_request(bot, method)
        except TelegramBadRequest as e:
            if name == "AnswerCallbackQuery" and "query is too old" in str(e):
                return True  # only the little clock on the button is lost; what the button does must still happen
            raise


def session():
    s = AiohttpSession(timeout=TIMEOUT)
    s.middleware(Steady())
    return s
