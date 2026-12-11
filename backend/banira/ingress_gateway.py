"""Publish the fixed resource upstream while keeping it on an internal bridge."""

import asyncio
from contextlib import suppress

LIMIT = 128


async def copy(reader, writer):
    while chunk := await reader.read(64 * 1024):
        writer.write(chunk)
        await writer.drain()
    writer.write_eof()


async def start():
    slots = asyncio.Semaphore(LIMIT)

    async def forward(client, outgoing):
        if slots.locked():
            outgoing.close()
            return
        async with slots:
            peer = None
            try:
                async with asyncio.timeout(5):
                    incoming, peer = await asyncio.open_connection("resources", 5001)
                async with asyncio.timeout(180), asyncio.TaskGroup() as group:
                    group.create_task(copy(client, peer))
                    group.create_task(copy(incoming, outgoing))
            except (OSError, TimeoutError, ExceptionGroup):
                pass
            finally:
                for stream in (peer, outgoing):
                    if stream is not None:
                        stream.close()
                        with suppress(OSError, TimeoutError):
                            async with asyncio.timeout(2):
                                await stream.wait_closed()

    server = await asyncio.start_server(forward, "0.0.0.0", 5001, backlog=64)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(start())
