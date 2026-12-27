<p align="center"><img src="docs/assets/banner.png" alt="pyqlat: Build GraphQL schemas in Python from type hints and Pydantic models" width="880"></p>
<p align="center"><strong>Build GraphQL schemas in Python from type hints and Pydantic models</strong></p>
<p align="center"><a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-pyqlat" alt="License"></a> <a href="https://github.com/conao3/python-pyqlat/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-pyqlat?style=flat" alt="GitHub stars"></a></p>
<p align="center"><a href="#installation">Installation</a> | <a href="#quick-start">Quick Start</a> | <a href="#documentation">Documentation</a> | <a href="#license">License</a></p>

Writing GraphQL schemas by hand in SDL forces you to maintain duplicate type definitions alongside your Python data models. pyqlat constructs `graphql-core` schemas directly from standard Python type hints and Pydantic models, keeping resolver signatures and schema definitions in one place.

## Installation

Install the `grance` package from PyPI:

```bash
pip install grance
```

Or add it with Poetry:

```bash
poetry add grance
```

## Quick Start

Register queries and mutations on a `Grance` instance and execute operations against the generated schema:

```python
from pydantic import BaseModel
from grance import Grance

app = Grance()


class User(BaseModel):
    id: int
    name: str


@app.query("user")
def get_user(id: int) -> User:
    return User(id=id, name="Alice")


@app.mutation("renameUser")
def rename_user(id: int, name: str) -> User:
    return User(id=id, name=name)


result = app.execute("{ user(id: 1) { id name } }")
print(result.data)
```

Output:

```python
{'user': {'id': 1, 'name': 'Alice'}}
```

Access the underlying `graphql-core` schema object through `app.schema`, or serve it over HTTP with `PyqlatASGI`.

## Capabilities

- Type-hint schema generation for Pydantic models, lists, optional fields, enums, unions, and interfaces
- Decorator registration via `@app.query("name")` and `@app.mutation("name")`
- Direct execution with `app.execute(...)` and `graphql-core` interoperability via `app.schema`
- Built-in ASGI adapter (`PyqlatASGI`) for serving GraphQL endpoints

## Documentation

See [docs/reference.md](docs/reference.md) for full examples covering input objects, enums, unions, interfaces, and ASGI deployment.

## License

Apache-2.0. See [LICENSE](LICENSE) for details.
