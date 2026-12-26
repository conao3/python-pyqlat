<p align="center"><img src="docs/assets/banner.png" alt="pyqlat: Build GraphQL schemas in Python from type hints and Pydantic models" width="880"></p>

<p align="center"><strong>Build GraphQL schemas in Python from type hints and Pydantic models</strong></p>

<p align="center"><a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-pyqlat" alt="License"></a> <a href="https://github.com/conao3/python-pyqlat/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-pyqlat?style=flat" alt="GitHub stars"></a></p>

<p align="center"><a href="#installation">Installation</a> | <a href="#quick-start">Quick Start</a> | <a href="#license">License</a> | <a href="#contributing">Contributing</a></p>

<h1>pyqlat</h1>

A type-driven GraphQL schema builder for Python. Define your GraphQL API using native Python type hints and Pydantic models.

## Overview

Grance eliminates the boilerplate typically associated with GraphQL schema definition. Instead of manually defining types, fields, and resolvers separately, you write standard Python functions with type annotations and Grance generates the corresponding GraphQL schema automatically.

## Features

- Automatic schema generation from Python type hints
- Pydantic model support for complex object types
- Built-in field name conversion (snake_case to camelCase)
- Seamless integration with graphql-core
- Support for nullable types, lists, and nested or recursive objects
- Query and mutation resolvers with support for GraphQL variables and context

## Installation

```bash
pip install grance
```

Or with Poetry:

```bash
poetry add grance
```

## Quick Start

```python
import grance

app = grance.Grance()

@app.query("hello")
def hello() -> str:
    return "world"

result = app.execute("{ hello }")
print(result.data)  # {'hello': 'world'}
```

## Working with Arguments

```python
@app.query("greet")
def greet(name: str) -> str:
    return f"Hello, {name}!"

# Query: { greet(name: "Alice") }
```

Arguments without a default are required unless the type permits `None`.
Omitting a nullable argument with no Python default passes `None`; arguments with
a default use that value when omitted. Passing an explicit GraphQL `null` to a
nullable argument passes `None` even if the Python default is something else.

Query and mutation names and their arguments are converted to camelCase by
default. Pydantic output field names are kept as written on the model.

## Using Pydantic Models

```python
from pydantic import BaseModel

class User(BaseModel):
    id: int
    name: str
    email: str | None

@app.query("user")
def get_user(id: int) -> User:
    return User(id=id, name="Alice", email="alice@example.com")

# Query: { user(id: 1) { id name email } }
```

## Mutations and execution options

Register mutations with `@app.mutation(...)` using the same type annotations as
queries. A schema still needs a query field, even if a client only runs mutations.

```python
import grance
from graphql import GraphQLResolveInfo

app = grance.Grance()

@app.query("current_name")
def current_name(info: GraphQLResolveInfo) -> str:
    return info.context["name"]

@app.mutation("set_name")
def set_name(new_name: str, info: GraphQLResolveInfo) -> str:
    info.context["name"] = new_name
    return new_name

result = app.execute(
    """
    query Read { currentName }
    mutation Update($name: String!) { setName(newName: $name) }
    """,
    operation_name="Update",
    variable_values={"name": "Alice"},
    context_value={"name": "Guest"},
)
print(result.data)  # {'setName': 'Alice'}
```

The optional resolver parameters `info` and `obj` receive the GraphQL resolve
information and the root object (`root_value=`), respectively. These parameters
are not exposed to the client as arguments.
`execute()` runs synchronously; use `app.schema` with graphql-core directly if
you need to control execution yourself.

## Schema types

Pydantic models used as arguments become input objects with an `Input`
suffix. A resolver receives validated model instances, including nested
models and lists. Input and output fields use the Python field names.
Omitted fields use their Pydantic defaults or factories. A nullable field
without a default receives `None` when omitted.

```python
from datetime import date
from enum import Enum

import grance
from pydantic import BaseModel

class Priority(Enum):
    LOW = 1
    HIGH = 2

class Task(BaseModel):
    due: date
    priority: Priority = Priority.LOW

class Plan(BaseModel):
    tasks: list[Task]

app = grance.Grance()

@app.query("preview")
def preview(plan: Plan) -> Plan:
    return plan

# query($plan: PlanInput!) { preview(plan: $plan) { tasks { due priority } } }
# variables: {"plan": {"tasks": [{"due": "2026-01-01", "priority": "HIGH"}]}}
```

GraphQL uses enum member names. Resolvers receive Python enum members.
`datetime.date`, `datetime.datetime` and `uuid.UUID` map to `Date`, `DateTime`
and `UUID` respectively. Dates and timestamps use ISO 8601 strings. UUIDs
serialize as hyphenated strings. To register a custom scalar, call
`app.scalar(PythonType, graphql.GraphQLScalarType(...))` before registering
resolvers.

A return annotation such as `Cat | Dog` produces a GraphQL union named
`CatOrDog`. Each member must be an object type. To expose common fields
through a GraphQL interface, register a Pydantic base and its concrete
subclasses before defining the resolvers.

```python
class Animal(BaseModel):
    name: str

class Cat(Animal):
    lives: int

class Dog(Animal):
    breed: str

app.interface(Animal, Cat, Dog)

@app.query("pet")
def pet() -> Animal:
    return Cat(name="Milo", lives=9)

# { pet { name ... on Cat { lives } } }
```

## ASGI

Pass `application = app.asgi_app()` to an ASGI 3 server. The equivalent
constructor is `grance.PyqlatASGI(app, path="/graphql")`. Resolvers may be
synchronous or asynchronous and receive the request scope via `info.context`.

- POST a JSON object with `Content-Type: application/json` for queries or
  mutations. Include `query` and optionally `operationName` and `variables`.
- GET accepts the same parameters in the URL. Encode `variables` as a JSON
  object. GET mutations and unsupported methods return 405. Unsupported POST
  media types return 415.
- Invalid requests and GraphQL validation errors return 400 with an
  `errors` array. GraphQL execution returns 200 and can include both
  `data` and field errors.

## Requirements

- Python 3.12+
- graphql-core
- Pydantic 2.x

## License

Apache-2.0

## Contributing

### Pre-commit Hooks

This project uses pre-commit for code quality checks. To set up:

```bash
poetry run pre-commit install -t pre-commit
```
