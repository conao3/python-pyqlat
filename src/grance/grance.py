from __future__ import annotations

import inspect
import types as pytypes
import typing
from collections.abc import Callable
from typing import Any

import graphql
import pydantic.alias_generators

type GraphQLInputType[T: graphql.GraphQLType] = (
    graphql.GraphQLScalarType
    | graphql.GraphQLEnumType
    | graphql.GraphQLInputObjectType
    | graphql.GraphQLWrappingType[T]
)


type GraphQLInputInnerType = (
    graphql.GraphQLScalarType | graphql.GraphQLEnumType | graphql.GraphQLInputObjectType
)


type GraphQLOutputType[T: graphql.GraphQLType] = (
    graphql.GraphQLScalarType
    | graphql.GraphQLObjectType
    | graphql.GraphQLInterfaceType
    | graphql.GraphQLUnionType
    | graphql.GraphQLEnumType
    | graphql.GraphQLWrappingType[T]
)


type GraphQLOutputInnerType = (
    graphql.GraphQLScalarType
    | graphql.GraphQLObjectType
    | graphql.GraphQLInterfaceType
    | graphql.GraphQLUnionType
    | graphql.GraphQLEnumType
)


type GraphQLNullableType[T: graphql.GraphQLType] = (
    graphql.GraphQLScalarType
    | graphql.GraphQLObjectType
    | graphql.GraphQLInterfaceType
    | graphql.GraphQLUnionType
    | graphql.GraphQLEnumType
    | graphql.GraphQLInputObjectType
    | graphql.GraphQLList[T]
)


type ReturnType = type | pytypes.GenericAlias


class FieldType[T: GraphQLNullableType[graphql.GraphQLType]](pydantic.BaseModel):
    model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)

    type_: T
    required: bool = True

    def input_type(self) -> GraphQLInputType[T]:
        if self.required:
            return graphql.GraphQLNonNull(self.type_)
        else:
            type_ = typing.cast(GraphQLInputType[T], self.type_)
            return type_

    def output_type(self) -> GraphQLOutputType[T]:
        if self.required:
            return graphql.GraphQLNonNull(self.type_)
        else:
            type_ = typing.cast(GraphQLOutputType[T], self.type_)
            return type_


type InputTypeFunction[T: GraphQLNullableType[graphql.GraphQLType]] = Callable[
    [ReturnType],
    FieldType[T] | None,
]
type OutputTypeFunction[T: GraphQLNullableType[graphql.GraphQLType]] = Callable[
    [ReturnType],
    FieldType[T] | None,
]
type IdentityFunction[T] = Callable[[T], T]


class TypeConverter:
    def __init__(self) -> None:
        self.input_rules: dict[str, InputTypeFunction[Any]] = {}
        self.output_rules: dict[str, OutputTypeFunction[Any]] = {}
        self._model_types: dict[type[pydantic.BaseModel], graphql.GraphQLObjectType] = (
            {}
        )

    def copy(self) -> TypeConverter:
        """Copy the rules without sharing model types between schemas."""
        converter = TypeConverter()
        converter.input_rules.update(self.input_rules)
        converter.output_rules.update(self.output_rules)
        if self.input_rules.get("list") == self._input_list:
            converter.input_rules["list"] = converter._input_list
        if self.output_rules.get("list") == self._output_list:
            converter.output_rules["list"] = converter._output_list
        if self.output_rules.get("object") == self._output_object:
            converter.output_rules["object"] = converter._output_object
        return converter

    def _input_list(self, type_: ReturnType) -> FieldType[graphql.GraphQLList] | None:
        if typing.get_origin(type_) is list:
            (element,) = typing.get_args(type_)
            element_type = self.convert_input_type(element).input_type()
            return FieldType(type_=graphql.GraphQLList(element_type))
        return None

    def _output_list(self, type_: ReturnType) -> FieldType[graphql.GraphQLList] | None:
        if typing.get_origin(type_) is list:
            (element,) = typing.get_args(type_)
            element_type = self.convert_output_type(element).output_type()
            return FieldType(type_=graphql.GraphQLList(element_type))
        return None

    def _output_object(
        self,
        type_: ReturnType,
    ) -> FieldType[graphql.GraphQLObjectType] | None:
        if not isinstance(type_, type) or not issubclass(type_, pydantic.BaseModel):
            return None

        def fields() -> dict[str, graphql.GraphQLField]:
            result = {}
            for name, field in type_.model_fields.items():
                if field.annotation is None:
                    raise TypeError(
                        f"Field {name} of {type_.__name__} has no annotation",
                    )
                field_type = self.convert_output_type(field.annotation).output_type()
                result[name] = graphql.GraphQLField(field_type)
            return result

        if type_ not in self._model_types:
            # Lazy fields allow models to refer to a type already being defined.
            self._model_types[type_] = graphql.GraphQLObjectType(type_.__name__, fields)
        return FieldType(type_=self._model_types[type_])

    def input_type_rule[
        T: GraphQLNullableType[graphql.GraphQLType],
    ](
        self,
        name: str,
    ) -> IdentityFunction[InputTypeFunction[T]]:
        def _wrapper(func: InputTypeFunction[T]) -> InputTypeFunction[T]:
            self.input_rules[name] = func
            return func

        return _wrapper

    def output_type_rule[
        T: GraphQLNullableType[graphql.GraphQLType],
    ](
        self,
        name: str,
    ) -> IdentityFunction[OutputTypeFunction[T]]:
        def _wrapper(func: OutputTypeFunction[T]) -> OutputTypeFunction[T]:
            self.output_rules[name] = func
            return func

        return _wrapper

    def convert_input_type(self, type_: ReturnType) -> FieldType[GraphQLInputInnerType]:
        type_, nullable = peel_nullable(type_)

        # priority: last added rule -> first added rule
        for func in reversed(self.input_rules.values()):
            if ret := func(type_):
                ret.required = not nullable

                return ret

        raise TypeError(f"Cannot convert {type_} to GraphQL type")

    def convert_output_type(
        self,
        type_: ReturnType,
    ) -> FieldType[GraphQLOutputInnerType]:
        type_, nullable = peel_nullable(type_)

        # priority: last added rule -> first added rule
        for func in reversed(self.output_rules.values()):
            if ret := func(type_):
                ret.required = not nullable

                return ret

        raise TypeError(f"Cannot convert {type_} to GraphQL type")


type_converter = TypeConverter()


@type_converter.input_type_rule("str")
@type_converter.output_type_rule("str")
def is_str(type_: ReturnType) -> FieldType[graphql.GraphQLScalarType] | None:
    if isinstance(type_, type) and issubclass(type_, str):
        return FieldType(type_=graphql.GraphQLString)


@type_converter.input_type_rule("int")
@type_converter.output_type_rule("int")
def is_int(type_: ReturnType) -> FieldType[graphql.GraphQLScalarType] | None:
    if isinstance(type_, type) and issubclass(type_, int):
        return FieldType(type_=graphql.GraphQLInt)


@type_converter.input_type_rule("float")
@type_converter.output_type_rule("float")
def is_float(type_: ReturnType) -> FieldType[graphql.GraphQLScalarType] | None:
    if isinstance(type_, type) and issubclass(type_, float):
        return FieldType(type_=graphql.GraphQLFloat)


@type_converter.input_type_rule("bool")
@type_converter.output_type_rule("bool")
def is_bool(type_: ReturnType) -> FieldType[graphql.GraphQLScalarType] | None:
    if isinstance(type_, type) and issubclass(type_, bool):
        return FieldType(type_=graphql.GraphQLBoolean)


type_converter.input_type_rule("list")(type_converter._input_list)
type_converter.output_type_rule("list")(type_converter._output_list)
type_converter.output_type_rule("object")(type_converter._output_object)


def peel_nullable(type_: ReturnType) -> tuple[ReturnType, bool]:
    if typing.get_origin(type_) in (typing.Union, pytypes.UnionType):
        type_list = typing.get_args(type_)
        if len(type_list) > 2:
            raise TypeError(f"GraphQL does not support Union type {type_}{type_list}")

        if type(None) in type_list:
            type_a, type_b = type_list
            if type_a is type(None):
                inner_type = type_b
            else:
                inner_type = type_a
            return inner_type, True

    return type_, False


class Grance:
    def __init__(
        self,
        field_name_converter: (
            Callable[[str], str] | None
        ) = pydantic.alias_generators.to_camel,
        arg_name_converter: (
            Callable[[str], str] | None
        ) = pydantic.alias_generators.to_snake,
    ) -> None:
        self.field_name_converter: Callable[[str], str] = (
            field_name_converter if field_name_converter is not None else lambda x: x
        )
        self.arg_name_converter: Callable[[str], str] = (
            arg_name_converter if arg_name_converter is not None else lambda x: x
        )

        self._query: dict[str, graphql.GraphQLField] = {}
        self._mutation: dict[str, graphql.GraphQLField] = {}
        self._subscription: dict[str, graphql.GraphQLField] = {}
        self._type_converter = type_converter.copy()

    def _operation[**P, R](
        self,
        fields: dict[str, graphql.GraphQLField],
        name: str,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        field_name = self.field_name_converter(name)

        def register(func: Callable[P, R]) -> Callable[P, R]:
            signature = inspect.signature(func)
            hints = typing.get_type_hints(func)
            if "return" not in hints:
                raise TypeError(
                    f"Resolver {field_name!r} needs a return type annotation",
                )
            return_type = self._type_converter.convert_output_type(hints["return"])
            arguments: dict[str, graphql.GraphQLArgument] = {}
            injected = set()
            nullable_without_default: dict[str, None] = {}
            python_names = set()

            for parameter in signature.parameters.values():
                if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
                    if parameter.name in hints:
                        raise TypeError(
                            f"Resolver {field_name!r} cannot expose variadic argument "
                            f"{parameter.name!r}",
                        )
                    continue
                if parameter.kind == parameter.POSITIONAL_ONLY:
                    raise TypeError(
                        f"Resolver {field_name!r} cannot expose positional-only argument "
                        f"{parameter.name!r}",
                    )
                if parameter.name in {"obj", "info"}:
                    injected.add(parameter.name)
                    continue
                if parameter.name not in hints:
                    if parameter.default is not parameter.empty:
                        # An unannotated parameter with a default remains Python-only.
                        continue
                    raise TypeError(
                        f"Resolver {field_name!r} argument {parameter.name!r} "
                        "needs a type annotation",
                    )
                argument_name = self.field_name_converter(parameter.name)
                python_name = (
                    parameter.name
                    if self.arg_name_converter is pydantic.alias_generators.to_snake
                    else self.arg_name_converter(argument_name)
                )
                if (
                    argument_name in arguments
                    or python_name in python_names
                    or python_name in {"obj", "info"}
                ):
                    raise TypeError(
                        f"Resolver {field_name!r} argument {parameter.name!r} "
                        "has a conflicting converted name",
                    )
                python_names.add(python_name)
                argument_type = self._type_converter.convert_input_type(
                    hints[parameter.name],
                )
                default_value = parameter.default
                if default_value is parameter.empty:
                    default_value = graphql.Undefined
                    if not argument_type.required:
                        nullable_without_default[python_name] = None
                arguments[argument_name] = graphql.GraphQLArgument(
                    argument_type.input_type(),
                    default_value=default_value,
                    out_name=python_name,
                )

            def resolver(
                obj: Any,
                info: graphql.GraphQLResolveInfo,
                **kwargs: Any,
            ) -> R:
                values = nullable_without_default | kwargs
                if "obj" in injected:
                    values["obj"] = obj
                if "info" in injected:
                    values["info"] = info
                return func(**values)

            fields[field_name] = graphql.GraphQLField(
                return_type.output_type(),
                args=arguments,
                resolve=resolver,
            )
            return func

        return register

    def query[**P, R](self, name_: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
        return self._operation(self._query, name_)

    def mutation[**P, R](self, name: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
        return self._operation(self._mutation, name)

    def subscription[
        **P,
        R,
    ](
        self,
        name: str,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        def _subscription(func: Callable[P, R]) -> Callable[P, R]:
            def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                return func(*args, **kwargs)

            return wrapper

        return _subscription

    @property
    def schema(self) -> graphql.GraphQLSchema:
        return graphql.GraphQLSchema(
            query=graphql.GraphQLObjectType(
                name="Query",
                fields=self._query,
            ),
            mutation=(
                graphql.GraphQLObjectType(name="Mutation", fields=self._mutation)
                if self._mutation
                else None
            ),
        )

    def execute(
        self,
        query: str,
        *,
        root_value: Any = None,
        context_value: Any = None,
        variable_values: dict[str, Any] | None = None,
        operation_name: str | None = None,
    ) -> graphql.ExecutionResult:
        """Run a GraphQL document synchronously and return its result."""
        return graphql.graphql_sync(
            self.schema,
            query,
            root_value=root_value,
            context_value=context_value,
            variable_values=variable_values,
            operation_name=operation_name,
        )
