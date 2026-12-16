from __future__ import annotations

import asyncio

import fastapi
import grance
import httpx

grance_app = grance.Grance()
fastapi_app = fastapi.FastAPI()


@grance_app.query("hello")
def hello() -> str:
    return "world"


@fastapi_app.post("/graphql")
async def graphql(request: fastapi.Request) -> fastapi.Response:
    request_body_ = await request.body()
    request_body = request_body_.decode()

    return fastapi.responses.JSONResponse(
        grance_app.execute(request_body).formatted,
    )


def test_main():
    query = "{ hello }"
    expected = {
        "data": {
            "hello": "world",
        },
    }

    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=fastapi_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            return await client.post("/graphql", content=query)

    res = asyncio.run(request())
    assert res.status_code == 200
    assert res.json() == expected
