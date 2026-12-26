from __future__ import annotations

import inspect
import types as pytypes
import typing
from collections.abc import Callable
from enum import Enum
from typing import Any

import graphql
import pydantic.alias_generators

from .asgi import PyqlatASGI
from .scalars import SCALARS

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


def _resolve_model(
    value: Any,
    info: graphql.GraphQLResolveInfo,
    abstract_type: graphql.GraphQLAbstractType,
) -> str:
    return type(value).__name__


class _ModelDefault(dict[str, Any]):
    """Expose a model default to schema printing and introspection.

    Fields are converted lazily because input types may refer to later
    registrations. graphql-core reads internal values by subscription when printing
    a default, but reads external values with get() when coercing an omitted
    nullable input object.
    """

    def __init__(
        self,
        model: pydantic.BaseModel,
        type_: graphql.GraphQLInputObjectType,
    ) -> None:
        super().__init__(
            (name, value) for name, value in model if name in type(model).model_fields
        )
        self._type = type_

    def __getitem__(self, name: str) -> Any:
        return _schema_default(super().__getitem__(name), self._type.fields[name].type)

    def get(self, name: str, default: Any = None) -> Any:
        if name not in self:
            return default
        node = graphql.ast_from_value(self[name], self._type.fields[name].type)
        return default if node is None else graphql.value_from_ast_untyped(node)


def _schema_default(value: Any, type_: graphql.GraphQLInputType) -> Any:
    type_ = graphql.get_nullable_type(type_)
    if isinstance(value, pydantic.BaseModel) and graphql.is_input_object_type(type_):
        return _ModelDefault(value, type_)
    if isinstance(value, (list, tuple)) and graphql.is_list_type(type_):
        return [_schema_default(item, type_.of_type) for item in value]
    if graphql.is_enum_type(type_):
        # Models with use_enum_values hold the raw value instead of the member.
        for member in type_.values.values():
            if isinstance(member.value, Enum) and member.value.value == value:
                return member.value
    return value


class TypeConverter:
    def __init__(self) -> None:
        self.input_rules: dict[str, InputTypeFunction[Any]] = {}
        self.output_rules: dict[str, OutputTypeFunction[Any]] = {}
        self._model_types: dict[type[pydantic.BaseModel], graphql.GraphQLObjectType] = (
            {}
        )

        self.inputs: dict[type, graphql.GraphQLInputObjectType] = {}
        self.enums: dict[type, graphql.GraphQLEnumType] = {}
        self.unions: dict[tuple[type, ...], graphql.GraphQLUnionType] = {}
        self.interfaces: dict[type, graphql.GraphQLInterfaceType] = {}
        self.implementations: dict[type, list[graphql.GraphQLInterfaceType]] = {}
        self.scalars = SCALARS.copy()

    def copy(self) -> TypeConverter:
        """Bind built-in rules to fresh schema-local type caches."""
        converter = TypeConverter()
        converter.scalars.update(self.scalars)
        for source, target in (
            (self.input_rules, converter.input_rules),
            (self.output_rules, converter.output_rules),
        ):
            for name, rule in source.items():
                if getattr(rule, "__self__", None) is self:
                    rule = getattr(converter, rule.__name__)
                target[name] = rule
        return converter

    def _leaf(self, type_: ReturnType) -> FieldType | None:
        if type_ in self.scalars:
            return FieldType(type_=self.scalars[type_])
        if isinstance(type_, type) and issubclass(type_, Enum):
            if type_ not in self.enums:
                self.enums[type_] = graphql.GraphQLEnumType(
                    type_.__name__,
                    type_,
                    names_as_values=None,
                )
            return FieldType(type_=self.enums[type_])
        return None

    def _input_object(self, type_: ReturnType) -> FieldType | None:
        if not isinstance(type_, type) or not issubclass(type_, pydantic.BaseModel):
            return None

        def fields() -> dict[str, graphql.GraphQLInputField]:
            result = {}
            for name, field in type_.model_fields.items():
                converted = self.convert_input_type(field.annotation)
                default = graphql.Undefined
                if field.default_factory is not None:
                    # Leave omitted values to Pydantic so factories run per instance.
                    converted.required = False
                elif not field.is_required():
                    default = field.default
                elif not converted.required:
                    default = None
                result[name] = graphql.GraphQLInputField(
                    converted.input_type(),
                    default_value=default,
                )
            return result

        def construct(values: dict[str, Any]) -> pydantic.BaseModel:
            try:
                return type_.model_validate(values, by_name=True)
            except pydantic.ValidationError as exc:
                raise graphql.GraphQLError(
                    f"Invalid {type_.__name__} input: {exc.errors()[0]['msg']}",
                ) from exc

        if type_ not in self.inputs:
            self.inputs[type_] = graphql.GraphQLInputObjectType(
                type_.__name__ + "Input",
                fields,
                out_type=construct,
            )
        return FieldType(type_=self.inputs[type_])

    def _union(self, type_: ReturnType) -> FieldType | None:
        if typing.get_origin(type_) not in (typing.Union, pytypes.UnionType):
            return None
        members = typing.get_args(type_)
        if members not in self.unions:
            objects = [self.convert_output_type(member).type_ for member in members]
            if not all(isinstance(obj, graphql.GraphQLObjectType) for obj in objects):
                raise TypeError("GraphQL union members must be object types")
            self.unions[members] = graphql.GraphQLUnionType(
                "Or".join(obj.name for obj in objects),
                objects,
                resolve_type=_resolve_model,
            )
        return FieldType(type_=self.unions[members])

    def _fields(
        self,
        model: type[pydantic.BaseModel],
    ) -> dict[str, graphql.GraphQLField]:
        return {
            name: graphql.GraphQLField(
                self.convert_output_type(field.annotation).output_type(),
            )
            for name, field in model.model_fields.items()
        }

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
    ) -> FieldType[graphql.GraphQLObjectType | graphql.GraphQLInterfaceType] | None:
        if not isinstance(type_, type) or not issubclass(type_, pydantic.BaseModel):
            return None

        if type_ in self.interfaces:
            return FieldType(type_=self.interfaces[type_])
        if type_ not in self._model_types:
            # Lazy fields allow models to refer to a type already being defined.
            self._model_types[type_] = graphql.GraphQLObjectType(
                type_.__name__,
                lambda: self._fields(type_),
                interfaces=lambda: self.implementations.get(type_, []),
            )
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
                return ret.model_copy(update={"required": not nullable})

        raise TypeError(f"Cannot convert {type_} to GraphQL type")

    def convert_output_type(
        self,
        type_: ReturnType,
    ) -> FieldType[GraphQLOutputInnerType]:
        type_, nullable = peel_nullable(type_)

        # priority: last added rule -> first added rule
        for func in reversed(self.output_rules.values()):
            if ret := func(type_):
                return ret.model_copy(update={"required": not nullable})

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
type_converter.input_type_rule("object")(type_converter._input_object)
type_converter.output_type_rule("union")(type_converter._union)
type_converter.input_type_rule("leaf")(type_converter._leaf)
type_converter.output_type_rule("leaf")(type_converter._leaf)


def peel_nullable(type_: ReturnType) -> tuple[ReturnType, bool]:
    if typing.get_origin(type_) in (typing.Union, pytypes.UnionType):
        args = typing.get_args(type_)
        if type(None) in args:
            return (
                typing.Union[tuple(arg for arg in args if arg is not type(None))],
                True,
            )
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
        self.arg_name_converter = arg_name_converter

        self._query: dict[str, graphql.GraphQLField] = {}
        self._mutation: dict[str, graphql.GraphQLField] = {}
        self._type_converter = type_converter.copy()

    def asgi_app(self, path: str = "/graphql") -> PyqlatASGI:
        return PyqlatASGI(self, path=path)

    def scalar(self, python_type: type, scalar: graphql.GraphQLScalarType) -> None:
        self._type_converter.scalars[python_type] = scalar

    def interface(
        self,
        base: type[pydantic.BaseModel],
        *models: type[pydantic.BaseModel],
    ) -> None:
        """Register a Pydantic interface and concrete subclasses before resolvers."""
        converter = self._type_converter
        if (
            not models
            or not issubclass(base, pydantic.BaseModel)
            or any(model is base or not issubclass(model, base) for model in models)
        ):
            raise TypeError("An interface needs concrete Pydantic subclasses")
        if base in converter.interfaces or base in converter._model_types:
            raise TypeError(f"{base.__name__} is already registered")
        interface = graphql.GraphQLInterfaceType(
            base.__name__,
            lambda: converter._fields(base),
            resolve_type=_resolve_model,
        )
        converter.interfaces[base] = interface
        for model in dict.fromkeys(models):
            converter.implementations.setdefault(model, []).append(interface)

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
            model_defaults: dict[str, tuple[Any, Any]] = {}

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
                    if self.arg_name_converter is None
                    or self.arg_name_converter is pydantic.alias_generators.to_snake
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
                elif graphql.is_input_object_type(
                    graphql.get_named_type(argument_type.type_),
                ):
                    default_value = _schema_default(default_value, argument_type.type_)
                    model_defaults[python_name] = (default_value, parameter.default)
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
                for name, (exposed, default) in model_defaults.items():
                    if values.get(name) is exposed:
                        values[name] = default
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
        raise NotImplementedError("Grance does not support GraphQL subscriptions yet.")

    @property
    def schema(self) -> graphql.GraphQLSchema:
        return graphql.GraphQLSchema(
            types=[
                self._type_converter.convert_output_type(model).type_
                for model in self._type_converter.implementations
            ],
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
