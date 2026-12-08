"""Gateway: simulator OPC UA server ↔ MQTT broker (docs/spec.md §2 "OPC UA 연결과 gateway", D-20)."""

import asyncio
import logging
import signal
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from .bridge import SIMULATOR_CLIENT, Bridge
from .config import Settings
from .payloads import connection_payload
from .topics import CMD_FILTER, DISPATCH_TOPIC, connection_topic

log = logging.getLogger("gateway")

CLIENT_ID = "gateway"
CONNECTION_TOPIC = connection_topic(CLIENT_ID)


class PahoMqtt:
    """The Bridge's view of paho. publish() is thread-safe in paho."""

    def __init__(self, client: mqtt.Client):
        self.client = client

    def publish(self, topic: str, payload: str, qos: int, retain: bool = False) -> mqtt.MQTTMessageInfo:
        return self.client.publish(topic, payload, qos=qos, retain=retain)

    def is_connected(self) -> bool:
        return self.client.is_connected()

    async def wait_published(self, handles: list, timeout: float) -> int:
        return await asyncio.to_thread(_wait_all, handles, timeout)


def _wait_all(handles: list[mqtt.MQTTMessageInfo], timeout: float) -> int:
    deadline = time.monotonic() + timeout
    for i, info in enumerate(handles):
        try:
            info.wait_for_publish(max(0.0, deadline - time.monotonic()))
        except (RuntimeError, ValueError):  # not connected / queue full: not sent
            return i
        if not info.is_published():
            return i
    return len(handles)


def now() -> datetime:
    return datetime.now(timezone.utc)


async def run(settings: Settings, stop: asyncio.Event) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    bridge = Bridge(PahoMqtt(client), settings.opcua_url, settings.reconnect_s)
    # The broker publishes this for us if the gateway's connection drops without a clean disconnect.
    client.will_set(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, now()), qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe([(CMD_FILTER, 1), (DISPATCH_TOPIC, 1)])
        client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, True, now()), qos=1, retain=True)
        bridge.post(("mqtt_connected",))

    def on_disconnect(client, userdata, flags, reason_code, properties):
        log.warning("MQTT disconnected (%s)", reason_code)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    # paho thread: only hand the message over to the asyncio loop
    client.message_callback_add(CMD_FILTER, lambda c, u, msg: bridge.post(("cmd", msg.payload)))
    client.message_callback_add(DISPATCH_TOPIC, lambda c, u, msg: bridge.post(("dispatch", msg.payload)))

    log.info("OPC UA %s <-> MQTT %s:%d", settings.opcua_url, settings.mqtt_host, settings.mqtt_port)
    bridge_task = asyncio.create_task(bridge.run(stop))
    client.connect_async(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()
    try:
        await bridge_task
    finally:
        # Clean stop: the simulator's state becomes unknown, and the gateway is offline.
        infos = [
            client.publish(connection_topic(SIMULATOR_CLIENT), connection_payload(SIMULATOR_CLIENT, False, now()),
                           qos=1, retain=True),
            client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, now()), qos=1, retain=True),
        ]
        if _wait_all(infos, 2.0) < len(infos):
            log.warning("could not publish offline status before exit")
        client.disconnect()
        client.loop_stop()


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
