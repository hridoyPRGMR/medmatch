import asyncio
import sys

import uvicorn

from cod_recon_api.main import app


async def serve() -> None:
    config = uvicorn.Config(app, host="127.0.0.1", port=8000)
    await uvicorn.Server(config).serve()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.run(serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(serve())
