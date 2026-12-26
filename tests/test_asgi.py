from __future__ import annotations

import asyncio
import json
from datetime import date
from urllib.parse import urlencode

import pytest
from grance import Grance
from grance import PyqlatASGI
from pydantic import BaseModel
from pydantic import Field


@pytest.fixture
def app():
    api = Grance()
    changes = []

    @api.query("hello")
    async def hello(info, who: str = "world") -> str:
        await asyncio.sleep(0)
        return f"{info.context['method']} {who}"

    @api.query("count")
    def count() -> int:
        return len(changes)

    @api.mutation("add")
    def add(value: int) -> int:
        changes.append(value)
        return sum(changes)

    @api.query("fail")
    def fail() -> str | None:
        raise ValueError("failed")

    return api.asgi_app()


def exchange(app, scope, events):
    sent = []
    incoming = iter(events)

    async def receive():
        return next(incoming)

    async def send(message):
        sent.append(message)

    asyncio.run(app({"asgi": {"version": "3.0"}, **scope}, receive, send))
    return sent


def request(
    app,
    payload=None,
    *,
    method="POST",
    path="/graphql",
    media=b"Application/JSON; charset=utf-8",
):
    scope = {
        "type": "http",
        "path": path,
        "method": method,
        "headers": [(b"content-type", media)] if media else [],
    }
    if method == "GET":
        scope["query_string"] = urlencode(payload or {}).encode()
        events = []
    else:
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        events = [
            {"type": "http.request", "body": body[:5], "more_body": True},
            {"type": "http.request", "body": body[5:]},
        ]
    start, end = exchange(app, scope, events)
    assert start["type"] == "http.response.start"
    headers = dict(start["headers"])
    assert headers[b"content-type"] == b"application/json"
    assert int(headers[b"content-length"]) == len(end["body"])
    assert end["type"] == "http.response.body"
    assert not end.get("more_body")
    return start["status"], headers, json.loads(end["body"])


DOCUMENT = "query Read($who: String!) { hello(who:$who) } mutation Write($n:Int!) { add(value:$n) }"


def test_query_and_mutation(app):
    assert isinstance(app, PyqlatASGI)
    status, _, body = request(app, {"query": "{hello}"})
    assert (status, body) == (200, {"data": {"hello": "POST world"}})
    status, _, body = request(
        app,
        {"query": DOCUMENT, "variables": {"n": 4}, "operationName": "Write"},
    )
    assert (status, body) == (200, {"data": {"add": 4}})
    status, _, body = request(
        app,
        {
            "query": DOCUMENT,
            "variables": json.dumps({"who": "a + b"}),
            "operationName": "Read",
        },
        method="GET",
    )
    assert (status, body) == (200, {"data": {"hello": "GET a + b"}})


def test_get_mutation_has_no_effect(app):
    status, headers, body = request(
        app,
        {"query": DOCUMENT, "operationName": "Write", "variables": '{"n":1}'},
        method="GET",
    )
    assert status == 405
    assert headers[b"allow"] == b"POST"
    assert body["errors"]
    assert request(app, {"query": "{ count }"})[2] == {"data": {"count": 0}}


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"method": "DELETE"}, 405),
        ({"path": "/other"}, 404),
        ({"media": None}, 415),
        ({"media": b"text/plain"}, 415),
        ({"media": b"application/jsonp"}, 415),
        ({"payload": b"{"}, 400),
        ({"payload": b'{"query":"{count}", "variables":{"x":NaN}}'}, 400),
        ({"payload": b"\xff"}, 400),
        ({"payload": []}, 400),
        ({"payload": {}}, 400),
        ({"payload": {"query": 1}}, 400),
        ({"payload": {"query": "{hello}", "variables": []}}, 400),
        ({"payload": {"query": "{hello}", "operationName": 1}}, 400),
        ({"method": "GET", "payload": {"query": "{hello}", "variables": "{"}}, 400),
        ({"payload": {"query": "{"}}, 400),
        ({"payload": {"query": "{unknown}"}}, 400),
        ({"payload": {"query": DOCUMENT}}, 400),
        ({"payload": {"query": DOCUMENT, "operationName": "Read"}}, 400),
    ],
)
def test_request_errors(app, options, expected):
    status, headers, body = request(app, **options)
    assert status == expected
    assert body["errors"][0]["message"]
    if expected == 405:
        assert headers[b"allow"] == b"GET, POST"


def test_partial_data(app):
    status, _, body = request(app, {"query": "{ hello fail }"})
    assert status == 200
    assert body["data"] == {"hello": "POST world", "fail": None}
    assert body["errors"][0]["path"] == ["fail"]
    assert body["errors"][0]["locations"] == [{"line": 1, "column": 9}]


def test_lifespan_and_disconnect(app):
    assert exchange(
        app,
        {"type": "lifespan"},
        [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}],
    ) == [{"type": "lifespan.startup.complete"}, {"type": "lifespan.shutdown.complete"}]
    assert (
        exchange(
            app,
            {
                "type": "http",
                "method": "POST",
                "path": "/graphql",
                "headers": [(b"content-type", b"application/json")],
            },
            [{"type": "http.disconnect"}],
        )
        == []
    )
    assert exchange(app, {"type": "websocket"}, []) == [{"type": "websocket.close"}]


class Event(BaseModel):
    day: date
    seats: int = Field(gt=0)


def test_custom_path_and_input_validation():
    api = Grance()

    @api.query("event")
    def event(value: Event) -> Event:
        return value

    app = PyqlatASGI(api, path="/api")
    query = "query($v: EventInput!) { event(value: $v) { day seats } }"
    value = {"day": "2025-01-01", "seats": 2}
    params = {"query": query, "variables": {"v": value}}
    status, _, body = request(app, params, path="/api")
    assert (status, body) == (200, {"data": {"event": value}})
    value["seats"] = 0
    status, _, body = request(app, params, path="/api")
    assert status == 400
    assert "Invalid Event input" in body["errors"][0]["message"]
