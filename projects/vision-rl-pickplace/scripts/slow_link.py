"""A slow network link for testing the remote control: a TCP proxy with delay and a bandwidth cap.

    python scripts/serve_remote.py --task place                     # the server, port 8000
    python scripts/slow_link.py --down-kbps 1600 --up-kbps 750 --rtt-ms 150     # "Slow 4G" on port 8100
    # then open http://127.0.0.1:8100/

Unlike the browser's built-in throttling, this is a real bottleneck for TCP:
bytes wait in a bounded queue at the link's rate, and when the queue is full
the proxy stops reading, so backpressure reaches the server as it would over a
real slow connection. Each direction then adds half the round-trip time.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib


async def pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, rate_bps: float, delay_s: float,
               queue_bytes: int) -> None:
    loop = asyncio.get_running_loop()
    fifo: collections.deque[bytes] = collections.deque()
    queued = 0
    more, space = asyncio.Event(), asyncio.Event()
    done = False

    async def take_in() -> None:
        nonlocal queued, done
        while data := await reader.read(4096):
            while queued + len(data) > queue_bytes:       # full: stop reading, the sender's TCP backs off
                space.clear()
                await space.wait()
            fifo.append(data)
            queued += len(data)
            more.set()
        done = True
        more.set()

    async def send_out() -> None:
        nonlocal queued
        free_at = loop.time()
        while True:
            while not fifo:
                if done:
                    await asyncio.sleep(delay_s)          # let the last bytes arrive
                    writer.close()
                    return
                more.clear()
                await more.wait()
            data = fifo.popleft()
            free_at = max(loop.time(), free_at) + len(data) * 8 / rate_bps    # serialisation at the link rate
            await asyncio.sleep(free_at - loop.time())
            queued -= len(data)
            space.set()
            loop.call_later(delay_s, writer.write, data)                     # propagation

    await asyncio.gather(take_in(), send_out())


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listen", type=int, default=8100)
    parser.add_argument("--target", default="127.0.0.1:8000")
    parser.add_argument("--down-kbps", type=float, default=1600, help="server -> browser")
    parser.add_argument("--up-kbps", type=float, default=750, help="browser -> server")
    parser.add_argument("--rtt-ms", type=float, default=150)
    parser.add_argument("--queue-kb", type=float, default=32, help="bottleneck buffer per direction")
    args = parser.parse_args()
    host, port = args.target.rsplit(":", 1)
    delay, queue = args.rtt_ms / 2000, int(args.queue_kb * 1024)

    async def handle(c_reader: asyncio.StreamReader, c_writer: asyncio.StreamWriter) -> None:
        try:
            s_reader, s_writer = await asyncio.open_connection(host, int(port))
        except OSError:
            c_writer.close()
            return
        with contextlib.suppress(ConnectionError):
            await asyncio.gather(pump(c_reader, s_writer, args.up_kbps * 1000, delay, queue),
                                 pump(s_reader, c_writer, args.down_kbps * 1000, delay, queue))

    server = await asyncio.start_server(handle, "127.0.0.1", args.listen)
    print(f"slow link on http://127.0.0.1:{args.listen}/ -> {args.target}: down {args.down_kbps:g} kbit/s, "
          f"up {args.up_kbps:g} kbit/s, RTT {args.rtt_ms:g} ms", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
