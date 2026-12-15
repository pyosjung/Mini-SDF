"""Line simulator: an OPC UA server (docs/spec.md §2 "OPC UA 연결과 gateway", D-20).

The gateway connects to it and bridges to MQTT; the simulator itself no longer uses MQTT.
"""

import asyncio
import logging
import signal
from datetime import datetime, timezone

from .config import LINE, Settings, buffer_capacities
from .line import Line
from .orders import OrderQueue
from .server import LineServer
from .state import StateStore, load
from .units import UnitBuffer

log = logging.getLogger("simulator")

# On SIGTERM, wait this long after the last tick before closing the server, so the gateway reads
# that tick (its subscription publishes every 200 ms). The seq goes on after a warm restart, so an
# unread last tick would show up as a telemetry gap (docs/spec.md §1 "simulator 재시작과 상태 보존").
SHUTDOWN_GRACE_S = 1.0


def boot_id(now: datetime) -> str:
    """Cold start time YYYYMMDDHHMMSS (UTC); a warm restart keeps the saved one. MES uses it for the boot handshake; free-run unit ids
    start with it, so they never repeat across restarts."""
    return now.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def build_line(settings: Settings, now: datetime) -> Line:
    boot = boot_id(now)
    return Line(
        LINE,
        buffer_capacities(LINE),
        OrderQueue(free_run=settings.free_run, boot_id=boot),
        boot_id=boot,
        seed=settings.seed,
    )


def start_line(settings: Settings, now: datetime) -> tuple[Line, UnitBuffer, bool]:
    """Warm restart from the state file if it can be used, else cold start. Returns
    (line, unit buffer, warm) (docs/spec.md §1 "simulator 재시작과 상태 보존")."""
    restored = load(settings.state_file, settings)
    if restored is not None:
        return restored[0], restored[1], True
    return build_line(settings, now), UnitBuffer(settings.unit_buffer), False


async def run(settings: Settings, stop: asyncio.Event) -> None:
    line, units, warm = start_line(settings, datetime.now(timezone.utc))
    store = StateStore(settings.state_file, settings.speed, line, units)
    store.save()
    log.info(
        "%s (boot %s): %d units on the line, UnitSeq %d, state file %s",
        "warm restart" if warm else "cold start",
        line.boot_id,
        line.wip(),
        units.last_seq,
        settings.state_file or "off",
    )
    server = await LineServer.create(settings.opcua_endpoint, line, LINE, units, line.boot_id, store.save)
    dt = settings.tick_s * settings.speed
    async with server:
        log.info(
            "OPC UA server %s (boot %s): %d machines, tick=%.1fs, speed=x%.0f, free_run=%s",
            settings.opcua_endpoint,
            line.boot_id,
            len(line.machines),
            settings.tick_s,
            settings.speed,
            settings.free_run,
        )
        while not stop.is_set():
            now = datetime.now(timezone.utc)
            telemetry, units = line.step(dt, now)
            await server.publish_tick(now, telemetry, units)
            try:
                await asyncio.wait_for(stop.wait(), settings.tick_s)
            except asyncio.TimeoutError:
                pass
        await asyncio.sleep(SHUTDOWN_GRACE_S)  # no tick in between: the state on file stays the latest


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
