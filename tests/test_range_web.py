"""Reading a website that asks to slow down."""

import asyncio

import pytest
from range_web import Answer

from updown.more.range_markets import BETWEEN_REQUESTS, TOO_MANY, NoAnswer, Web


class Busy:
    """Gives these answers, one per request."""

    def __init__(self, *statuses):
        self.statuses = list(statuses)

    def get(self, url, **options):
        return Answer(self.statuses.pop(0), {"fine": True})


def read(web, *statuses):
    waits = []

    async def pause(seconds):
        waits.append(seconds)

    web.pause, web.session = pause, Busy(*statuses)
    try:
        return asyncio.run(web.json("https://example.org/data")), waits
    except NoAnswer as problem:
        return str(problem), waits


def test_a_website_that_is_asked_too_often_gets_a_real_break():
    found, waits = read(Web(tries=3), 429, 429, 200)
    assert found == {"fine": True}
    assert waits == [TOO_MANY, 2 * TOO_MANY, BETWEEN_REQUESTS]


def test_it_gives_up_when_the_website_keeps_refusing():
    found, waits = read(Web(tries=2), 429, 429)
    assert found == "example.org answered 429"
    assert len(waits) == 2


@pytest.mark.parametrize("status", [404, 500])
def test_other_refusals_are_tried_again_soon(status):
    _, waits = read(Web(tries=2), status, 200)
    assert waits == [0.5, BETWEEN_REQUESTS]
