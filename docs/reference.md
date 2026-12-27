# pyqlat Reference

Pydantic models, mutations, schema types, and ASGI integration. See [README.md](../README.md).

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
