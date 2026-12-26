from __future__ import annotations

from datetime import date
from datetime import datetime
from enum import IntEnum
from enum import StrEnum
from uuid import UUID

import graphql
import pytest
from grance import Grance
from pydantic import BaseModel
from pydantic import Field


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


class Rank(IntEnum):
    FIRST = 1


class Entry(BaseModel):
    color: Color
    rank: Rank = Rank.FIRST
    quantity: int = Field(gt=0)
    note: str | None


class Group(BaseModel):
    entries: list[Entry]
    children: list[Group] = Field(default_factory=list)


@pytest.fixture
def groups():
    app = Grance()

    @app.query("echo")
    def echo(group: Group) -> Group:
        assert isinstance(group, Group)
        assert isinstance(group.entries[0].color, Color)
        return group

    return app


def test_nested_inputs_and_enum_defaults(groups):
    result = groups.execute("""{
        echo(group: {entries: [{color: RED, quantity: 2}], children: [{entries: []}]}) {
            entries { color rank note }
            children { entries { color } }
        }
    }""")
    assert not result.errors
    assert result.data == {
        "echo": {
            "entries": [{"color": "RED", "rank": "FIRST", "note": None}],
            "children": [{"entries": []}],
        },
    }
    schema = graphql.print_schema(groups.schema)
    assert "rank: Rank! = FIRST" in schema
    assert "children: [GroupInput!]" in schema
    assert schema.count("enum Color {") == 1


@pytest.mark.parametrize(
    "entry",
    [
        {"color": "BLUE", "quantity": 3},
        {"color": "bad", "quantity": 1},
        {"color": "RED", "quantity": 0},
        {"quantity": 1},
        {"color": "RED", "quantity": 1, "extra": True},
    ],
)
def test_input_variables(groups, entry):
    result = groups.execute(
        "query($g: GroupInput!) { echo(group:$g) { entries { color } } }",
        variable_values={"g": {"entries": [entry]}},
    )
    if entry["quantity"] == 3:
        assert not result.errors
        assert result.data == {"echo": {"entries": [{"color": "BLUE"}]}}
    else:
        assert result.errors
        assert result.data is None


class Animal(BaseModel):
    name: str


class Dog(Animal):
    bark: bool


class Cat(Animal):
    lives: int


def test_interface_and_nullable_union():
    app = Grance()
    app.interface(Animal, Dog, Cat)

    @app.query("animals")
    def animals() -> list[Animal]:
        return [Dog(name="spot", bark=True)]

    @app.query("pets")
    def pets() -> list[Cat | Dog | None]:
        return [Cat(name="milo", lives=9), None]

    result = app.execute("""{
        animals { __typename name ... on Dog { bark } }
        pets { __typename ... on Animal { name } ... on Cat { lives } }
    }""")
    assert not result.errors
    assert result.data == {
        "animals": [{"__typename": "Dog", "name": "spot", "bark": True}],
        "pets": [{"__typename": "Cat", "name": "milo", "lives": 9}, None],
    }
    assert "union CatOrDog = Cat | Dog" in graphql.print_schema(app.schema)


def test_interface_only_and_schema_isolation():
    app = Grance()
    app.interface(Animal, Cat)
    other = Grance()

    @app.query("animal")
    @other.query("animal")
    def animal() -> Animal:
        return Cat(name="cat", lives=8)

    assert app.execute("{ animal { ... on Cat { lives } } }").data == {
        "animal": {"lives": 8},
    }
    assert isinstance(other.schema.get_type("Animal"), graphql.GraphQLObjectType)


def test_unsupported_union():
    app = Grance()
    with pytest.raises(TypeError, match="object types"):

        @app.query("bad")
        def bad() -> Dog | int:
            return 1


@pytest.fixture
def scalars():
    app = Grance()

    @app.query("day")
    def day(value: date) -> date:
        assert type(value) is date
        return value

    @app.query("instant")
    def instant(value: datetime) -> datetime:
        assert isinstance(value, datetime)
        return value

    @app.query("key")
    def key(value: UUID) -> UUID:
        assert isinstance(value, UUID)
        return value

    return app


def test_scalar_round_trip(scalars):
    sample_uuid = "a8098c1a-f86e-11da-bd1a-00112444be1e"
    result = scalars.execute(
        'query($id: UUID!) { day(value:"2024-02-29") instant(value:"2024-01-01T00:00:00Z") key(value:$id) }',
        variable_values={"id": sample_uuid},
    )
    assert not result.errors
    assert result.data == {
        "day": "2024-02-29",
        "instant": "2024-01-01T00:00:00+00:00",
        "key": sample_uuid,
    }


@pytest.mark.parametrize(
    "field",
    [
        'day(value:"2023-02-29")',
        'instant(value:"2020-01-01")',
        'key(value:"x")',
        "day(value:2)",
    ],
)
def test_invalid_scalars(scalars, field):
    assert scalars.execute("{" + field + "}").errors


class Code(str):
    pass


def test_custom_scalar():
    app = Grance()
    app.scalar(
        Code,
        graphql.GraphQLScalarType("Code", serialize=str.upper, parse_value=Code),
    )

    @app.query("code")
    def code(value: Code) -> Code:
        assert isinstance(value, Code)
        return value

    assert app.execute('{ code(value:"abc") }').data == {"code": "ABC"}
