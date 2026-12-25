import asyncio, socket
import test_core  # sets the environment
import aiohttp, main

def test_health_server(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("PORT", str(port))
    async def run():
        runner = await main.health_server()
        async with aiohttp.ClientSession() as c, c.get(f"http://127.0.0.1:{port}/") as r:
            assert await r.text() == "OK"
        await runner.cleanup()
    asyncio.run(run())
