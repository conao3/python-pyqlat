from __future__ import annotations

from collections.abc import Callable
from datetime import date
from datetime import datetime
from typing import Any
from uuid import UUID

import graphql


def _string_scalar(
    name: str,
    cls: type,
    parse: Callable[[str], Any],
    format_value: Callable[[Any], str],
) -> graphql.GraphQLScalarType:
    def parse_value(value: Any) -> Any:
        if isinstance(value, str):
            try:
                return parse(value)
            except ValueError:
                pass
        raise graphql.GraphQLError(f"Expected a valid {name} string")

    def parse_literal(
        node: graphql.ValueNode,
        variables: dict[str, Any] | None = None,
    ) -> Any:
        if not isinstance(node, graphql.StringValueNode):
            raise graphql.GraphQLError(f"Expected a {name} string", node)
        return parse_value(node.value)

    def serialize(value: Any) -> str:
        if not isinstance(value, cls) or (cls is date and isinstance(value, datetime)):
            raise graphql.GraphQLError(f"Expected a {name} value")
        return format_value(value)

    return graphql.GraphQLScalarType(
        name,
        serialize=serialize,
        parse_value=parse_value,
        parse_literal=parse_literal,
    )


def _datetime(value: str) -> datetime:
    if len(value) < 16 or value[10] not in "Tt ":
        raise ValueError
    return datetime.fromisoformat(value)


SCALARS = {
    date: _string_scalar("Date", date, date.fromisoformat, date.isoformat),
    datetime: _string_scalar("DateTime", datetime, _datetime, datetime.isoformat),
    UUID: _string_scalar("UUID", UUID, UUID, str),
}
