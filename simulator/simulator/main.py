"""Line simulator: an OPC UA server (docs/spec.md §2 "OPC UA 연결과 gateway", D-20).

The gateway connects to it and bridges to MQTT; the simulator itself no longer uses MQTT.
"""

import asyncio
import logging
import signal
import time
from datetime import datetime, timezone

from .config import LINE, Settings, buffer_capacities
from .line import Line
from .orders import OrderQueue
from .server import LineServer
from .units import UnitBuffer

log = logging.getLogger("simulator")


def boot_id(now: datetime) -> str:
    """Startup time YYYYMMDDHHMMSS (UTC): prefix of unit_id, so ids never repeat across restarts."""
    return now.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def build_line(settings: Settings, now: datetime) -> Line:
    return Line(
        LINE,
        buffer_capacities(LINE),
        OrderQueue(free_run=settings.free_run),
        boot_id=boot_id(now),
        seed=settings.seed,
    )


async def run(settings: Settings, stop: asyncio.Event) -> None:
    line = build_line(settings, datetime.now(timezone.utc))
    server = await LineServer.create(
        settings.opcua_endpoint, line, LINE, UnitBuffer(settings.unit_buffer), line.boot_id
    )
    dt = settings.tick_s * settings.speed
    async with server:
        started_at = time.monotonic()
        log.info(
            "OPC UA server %s (boot %s): %d machines, tick=%.1fs, speed=x%.0f, free_run=%s, dispatch grace %.0fs",
            settings.opcua_endpoint,
            line.boot_id,
            len(line.machines),
            settings.tick_s,
            settings.speed,
            settings.free_run,
            settings.dispatch_grace_s,
        )
        while not stop.is_set():
            now = datetime.now(timezone.utc)
            if not line.orders.started and time.monotonic() - started_at >= settings.dispatch_grace_s:
                line.orders.start()
                log.info("startup grace over: releasing units")
            telemetry, units = line.step(dt, now)
            await server.publish_tick(now, telemetry, units)
            try:
                await asyncio.wait_for(stop.wait(), settings.tick_s)
            except asyncio.TimeoutError:
                pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("asyncua").setLevel(logging.WARNING)

    async def amain() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # Windows: Ctrl+C raises KeyboardInterrupt instead
                pass
        await run(Settings(), stop)

    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
