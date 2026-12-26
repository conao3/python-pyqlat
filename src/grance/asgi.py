from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable
from collections.abc import Callable
from typing import Any
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl

import graphql

if TYPE_CHECKING:
    from .grance import Grance

type Message = dict[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]


async def _respond(
    send: Send,
    status: int,
    payload: Message,
    allow: bytes | None = None,
) -> None:
    body = json.dumps(payload, allow_nan=False).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    if allow:
        headers.append((b"allow", allow))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _error(message: str) -> Message:
    return {"errors": [{"message": message}]}


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant {value}")


async def _request(scope: Message, receive: Receive) -> Any:
    if scope["method"] == "GET":
        params = dict(
            parse_qsl(
                scope.get("query_string", b"").decode(),
                keep_blank_values=True,
                errors="strict",
            ),
        )
        if params.get("variables"):
            params["variables"] = json.loads(
                params["variables"],
                parse_constant=_invalid_constant,
            )
        else:
            params.pop("variables", None)
        if not params.get("operationName"):
            params.pop("operationName", None)
        return params

    body = bytearray()
    while True:
        event = await receive()
        if event["type"] == "http.disconnect":
            return graphql.Undefined
        body.extend(event.get("body", b""))
        if not event.get("more_body", False):
            return json.loads(body.decode(), parse_constant=_invalid_constant)


class PyqlatASGI:
    """Serve a Grance schema over HTTP with the ASGI scope as resolver context."""

    def __init__(self, app: Grance, path: str = "/graphql") -> None:
        self.app = app
        self.path = path

    async def __call__(self, scope: Message, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            while True:
                event = await receive()
                if event["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif event["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close"})
            return
        if scope["type"] != "http":
            raise ValueError("Unsupported ASGI scope")
        if scope["path"] != self.path:
            return await _respond(send, 404, _error("Not found"))
        method = scope["method"]
        if method not in ("GET", "POST"):
            return await _respond(send, 405, _error("Method not allowed"), b"GET, POST")
        if method == "POST":
            media = [
                v.partition(b";")[0].strip().lower()
                for k, v in scope.get("headers", [])
                if k.lower() == b"content-type"
            ]
            if media != [b"application/json"]:
                return await _respond(send, 415, _error("Expected application/json"))

        try:
            params = await _request(scope, receive)
        except (ValueError, RecursionError):
            return await _respond(send, 400, _error("Invalid JSON or encoding"))
        if params is graphql.Undefined:
            return
        if (
            not isinstance(params, dict)
            or not isinstance(params.get("query"), str)
            or not params["query"].strip()
        ):
            return await _respond(
                send,
                400,
                _error("Expected a non-empty query string"),
            )
        variables = params.get("variables")
        name = params.get("operationName")
        if variables is not None and not isinstance(variables, dict):
            return await _respond(send, 400, _error("Expected an object for variables"))
        if name is not None and not isinstance(name, str):
            return await _respond(
                send,
                400,
                _error("Expected a string for operationName"),
            )

        schema = self.app.schema
        try:
            document = graphql.parse(params["query"])
        except graphql.GraphQLError as exc:
            return await _respond(send, 400, {"errors": [exc.formatted]})
        operation = graphql.get_operation_ast(document, name)
        if (
            method == "GET"
            and operation
            and operation.operation == graphql.OperationType.MUTATION
        ):
            return await _respond(send, 405, _error("Mutations require POST"), b"POST")
        errors = graphql.validate(schema, document)
        if errors:
            return await _respond(
                send,
                400,
                {"errors": [error.formatted for error in errors]},
            )

        result = graphql.execute(
            schema,
            document,
            context_value=scope,
            variable_values=variables,
            operation_name=name,
        )
        if inspect.isawaitable(result):
            result = await result
        if result.errors and all(error.path is None for error in result.errors):
            return await _respond(
                send,
                400,
                {"errors": [error.formatted for error in result.errors]},
            )
        await _respond(send, 200, result.formatted)
