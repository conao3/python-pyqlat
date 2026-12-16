from __future__ import annotations

from typing import Any

import grance
import graphql
import pydantic
import pytest


class Item(pydantic.BaseModel):
    display_name: str


class Catalog(pydantic.BaseModel):
    featured: Item
    items: list[Item | None]


class Tree(pydantic.BaseModel):
    name: str
    children: list[Tree] = pydantic.Field(default_factory=list)


def assert_data(result: graphql.ExecutionResult, expected: dict[str, Any]) -> None:
    assert result.errors is None
    assert result.data == expected


def test_required_nullable_and_default_arguments():
    app = grance.Grance()

    @app.query("label")
    def label(
        required: str,
        nullable: str | None,
        suffix: str = "!",
        private_prefix="[",
    ) -> str:
        return f"{private_prefix}{required}:{nullable}]{suffix}"

    assert_data(app.execute('{ label(required: "yes") }'), {"label": "[yes:None]!"})
    assert_data(
        app.execute('{ label(required: "yes", nullable: null, suffix: "?") }'),
        {"label": "[yes:None]?"},
    )
    assert_data(
        app.execute('{ label(required: "yes", nullable: "maybe") }'),
        {"label": "[yes:maybe]!"},
    )
    result = app.execute("{ label }")
    assert result.data is None
    assert result.errors
    assert "argument 'required'" in result.errors[0].message
    assert 'label(required: String!, nullable: String, suffix: String! = "!")' in (
        graphql.print_schema(app.schema)
    )


def test_nullable_parameter_does_not_replace_an_explicit_default():
    app = grance.Grance()

    @app.query("nickname")
    def nickname(value: str | None = "anon") -> str | None:
        return value

    assert_data(app.execute("{ nickname }"), {"nickname": "anon"})
    assert_data(app.execute("{ nickname(value: null) }"), {"nickname": None})


def test_nullable_list_inputs_and_nested_model_outputs():
    app = grance.Grance()

    @app.query("catalog")
    def catalog(names: list[str | None]) -> Catalog:
        return Catalog(
            featured=Item(display_name="featured"),
            items=[Item(display_name=name) if name else None for name in names],
        )

    @app.query("single_item")
    def single_item() -> Item:
        return Item(display_name="single")

    @app.query("item_matrix")
    def item_matrix() -> list[list[Item | None]] | None:
        return [[Item(display_name="nested"), None]]

    assert_data(
        app.execute(
            """
            {
                catalog(names: ["one", null]) {
                    featured { display_name }
                    items { display_name }
                }
                singleItem { display_name }
                itemMatrix { display_name }
            }
            """,
        ),
        {
            "catalog": {
                "featured": {"display_name": "featured"},
                "items": [{"display_name": "one"}, None],
            },
            "singleItem": {"display_name": "single"},
            "itemMatrix": [[{"display_name": "nested"}, None]],
        },
    )
    schema = graphql.print_schema(app.schema)
    assert schema.count("type Item {") == 1
    assert "catalog(names: [String]!): Catalog!" in schema
    assert "itemMatrix: [[Item]!]" in schema


def test_recursive_models_are_reused_in_their_own_fields():
    app = grance.Grance()

    @app.query("tree")
    def tree() -> Tree:
        return Tree(name="root", children=[Tree(name="leaf")])

    assert_data(
        app.execute("{ tree { name children { name children { name } } } }"),
        {"tree": {"name": "root", "children": [{"name": "leaf", "children": []}]}},
    )


def test_mutation_and_execution_options_share_query_conventions():
    app = grance.Grance()

    @app.query("current_name")
    def current_name(obj, info: graphql.GraphQLResolveInfo) -> str:
        return f"{info.context['prefix']}{obj['name']}"

    assert app.schema.mutation_type is None

    @app.mutation("set_name")
    def set_name(
        *,
        new_name: str,
        info: graphql.GraphQLResolveInfo,
        obj: dict[str, str],
    ) -> Item:
        obj["name"] = new_name
        return Item(display_name=f"{info.context['prefix']}{new_name}")

    root = {"name": "initial"}
    context = {"prefix": "test:"}
    document = """
        query Read { currentName }
        mutation Update($name: String!) {
            setName(newName: $name) { display_name }
        }
    """

    assert_data(
        app.execute(
            document,
            root_value=root,
            context_value=context,
            operation_name="Read",
        ),
        {"currentName": "test:initial"},
    )
    assert_data(
        app.execute(
            document,
            root_value=root,
            context_value=context,
            operation_name="Update",
            variable_values={"name": "next"},
        ),
        {"setName": {"display_name": "test:next"}},
    )
    assert root == {"name": "next"}

    invalid = app.execute(document, operation_name="Update")
    assert invalid.errors
    assert "Variable '$name'" in invalid.errors[0].message

    assert list(app.schema.query_type.fields["currentName"].args) == []
    assert list(app.schema.mutation_type.fields["setName"].args) == ["newName"]


def test_default_name_mapping_uses_the_declared_python_parameter():
    app = grance.Grance()

    @app.query("label")
    def label(user_ID: str) -> str:
        return user_ID

    assert_data(app.execute('{ label(userId: "value") }'), {"label": "value"})


def test_custom_name_converters_are_preserved_for_queries_and_mutations():
    app = grance.Grance(field_name_converter=str.upper, arg_name_converter=str.lower)

    @app.query("lookup")
    def lookup(label: str) -> str:
        return label

    @app.mutation("rename")
    def rename(label: str) -> str:
        return label.capitalize()

    assert_data(app.execute('{ LOOKUP(LABEL: "x") }'), {"LOOKUP": "x"})
    assert_data(app.execute('mutation { RENAME(LABEL: "x") }'), {"RENAME": "X"})


def test_conflicting_argument_names_are_rejected():
    app = grance.Grance()

    with pytest.raises(TypeError, match="conflicting converted name"):

        @app.query("label")
        def label(user_id: str, userId: str) -> str:
            return user_id + userId


def test_missing_resolver_annotations_explain_the_problem():
    app = grance.Grance()

    with pytest.raises(TypeError, match="needs a return type annotation"):

        @app.query("label")
        def no_return():
            return "label"

    with pytest.raises(TypeError, match="argument 'value' needs a type annotation"):

        @app.query("label")
        def no_value(value) -> str:
            return value
