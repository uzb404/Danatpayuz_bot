import asyncio
import os
import uvicorn

from app.main import app
from app.bot import main as bot_main


async def main():
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        log_level="info",
    )
    server = uvicorn.Server(config)

    await asyncio.gather(
        server.serve(),
        bot_main(),
    )


if __name__ == "__main__":
    asyncio.run(main())
