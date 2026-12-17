"""
Campus-Wide MQTT Telemetry & Command Bridge for Raspberry Pi 5.

Connects outbound to a cloud or campus MQTT broker so `AutonomusCargoApp`
(Customer & Admin phone) can monitor live vehicle telemetry and send mission /
E-Stop / delivery confirmation commands across cellular networks (CGNAT-proof).

Topics (under `selcuk_cargo/v1/<vehicle_id>`):
  Publish (Pi -> App):
    - <prefix>/status        (QoS 1, retained, LWT {"online": false})
    - <prefix>/telemetry     (QoS 0, ~2 Hz VehicleTelemetry JSON)
    - <prefix>/mission       (QoS 1, retained DeliveryMission JSON)
    - <prefix>/cmd/ack       (QoS 1 command acknowledgements)
  Subscribe (App -> Pi, QoS 1):
    - <prefix>/cmd/assign_mission    {"start_station_id", "end_station_id", "cmd_id"}
    - <prefix>/cmd/confirm_delivery  {"cmd_id"}
    - <prefix>/cmd/estop             {"active": true|false, "cmd_id"}
    - <prefix>/cmd/calibrate_heading {"offset_deg": float} or {"true_heading_deg": float}
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import ssl
import threading
import time
from typing import Callable, Dict, Optional, Tuple


@dataclass
class MqttConfig:
    host: str = "broker.emqx.io"
    port: int = 1883
    use_tls: bool = False
    username: str = ""
    password: str = ""
    vehicle_id: str = "selcuk-arac-01"
    topic_root: str = "selcuk_cargo/v1"
    keepalive_s: int = 20

    @property
    def prefix(self) -> str:
        clean_root = self.topic_root.strip("/")
        clean_vid = self.vehicle_id.strip("/")
        return f"{clean_root}/{clean_vid}"


class MqttBridge:
    """
    Thread-safe wrapper around paho-mqtt (compatible with both v1 and v2 APIs).
    """

    def __init__(
        self,
        config: MqttConfig,
        on_assign_mission: Callable[[str, str], Tuple[bool, str]],
        on_confirm_delivery: Callable[[], Tuple[bool, str]],
        on_estop: Callable[[bool], Tuple[bool, str]],
        on_calibrate_heading: Optional[Callable[[Dict[str, object]], Tuple[bool, str]]] = None,
    ) -> None:
        self.config = config
        self._on_assign_mission = on_assign_mission
        self._on_confirm_delivery = on_confirm_delivery
        self._on_estop = on_estop
        self._on_calibrate_heading = on_calibrate_heading

        self._lock = threading.Lock()
        self._connected = False
        self._client = None
        self._last_error: Optional[str] = None
        self._started = False

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    @property
    def last_error(self) -> Optional[str]:
        with self._lock:
            return self._last_error

    def start(self) -> bool:
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            with self._lock:
                self._last_error = "paho-mqtt kurulu degil (pip install paho-mqtt)"
            print(f"[-] MQTT baslatilamadi: {self._last_error}")
            return False

        client_id = f"rpi5-{self.config.vehicle_id}-{int(time.time()) % 10000}"
        if hasattr(mqtt, "CallbackAPIVersion"):
            client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
                protocol=mqtt.MQTTv311,
            )
            client.on_connect = self._on_connect_v2
            client.on_disconnect = self._on_disconnect_v2
        else:
            client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)
            client.on_connect = self._on_connect_v1
            client.on_disconnect = self._on_disconnect_v1

        client.on_message = self._on_message

        if self.config.username:
            client.username_pw_set(self.config.username, self.config.password or None)

        if self.config.use_tls:
            client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

        # Last Will & Testament so mobile apps immediately see offline status
        lwt_payload = json.dumps({
            "online": False,
            "vehicle_id": self.config.vehicle_id,
            "reason": "connection_lost",
        })
        client.will_set(f"{self.config.prefix}/status", payload=lwt_payload, qos=1, retain=True)
        client.reconnect_delay_set(min_delay=1, max_delay=15)

        try:
            client.connect_async(self.config.host, self.config.port, keepalive=self.config.keepalive_s)
            client.loop_start()
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            print(f"[-] MQTT baglanti hatasi ({self.config.host}:{self.config.port}): {exc}")
            return False

        self._client = client
        self._started = True
        print(
            f"[+] MQTT Koprusu baslatildi: {self.config.host}:{self.config.port} "
            f"(TLS={'ON' if self.config.use_tls else 'OFF'}, Prefix='{self.config.prefix}')"
        )
        return True

    def stop(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                offline_payload = json.dumps({
                    "online": False,
                    "vehicle_id": self.config.vehicle_id,
                    "ts": int(time.time() * 1000),
                })
                client.publish(f"{self.config.prefix}/status", offline_payload, qos=1, retain=True)
                time.sleep(0.05)
                client.disconnect()
                client.loop_stop()
            except Exception:
                pass
        with self._lock:
            self._connected = False
            self._started = False

    def publish_telemetry(self, payload: Dict[str, object]) -> None:
        if not self.is_connected or self._client is None:
            return
        try:
            self._client.publish(
                f"{self.config.prefix}/telemetry",
                json.dumps(payload, separators=(",", ":")),
                qos=0,
                retain=False,
            )
        except Exception:
            pass

    def publish_mission(self, payload: Dict[str, object]) -> None:
        if not self.is_connected or self._client is None:
            return
        try:
            self._client.publish(
                f"{self.config.prefix}/mission",
                json.dumps(payload, separators=(",", ":")),
                qos=1,
                retain=True,
            )
        except Exception:
            pass

    def _publish_ack(self, cmd_id: str, action: str, ok: bool, message: str) -> None:
        if self._client is None:
            return
        ack = {
            "cmd_id": cmd_id,
            "action": action,
            "ok": ok,
            "message": message,
            "ts": int(time.time() * 1000),
        }
        try:
            self._client.publish(
                f"{self.config.prefix}/cmd/ack",
                json.dumps(ack, separators=(",", ":")),
                qos=1,
                retain=False,
            )
        except Exception:
            pass

    def _handle_connected(self, client) -> None:
        with self._lock:
            self._connected = True
            self._last_error = None
        prefix = self.config.prefix
        client.subscribe(f"{prefix}/cmd/#", qos=1)
        online_payload = json.dumps({
            "online": True,
            "vehicle_id": self.config.vehicle_id,
            "ts": int(time.time() * 1000),
        })
        client.publish(f"{prefix}/status", online_payload, qos=1, retain=True)
        print(f"[+] MQTT Broker baglandi ve '{prefix}/cmd/#' dinleniyor.")

    def _on_connect_v2(self, client, _userdata, _flags, reason_code, _properties) -> None:
        if getattr(reason_code, "is_failure", False) or str(reason_code) not in ("0", "Success"):
            with self._lock:
                self._connected = False
                self._last_error = f"Connect rejected: {reason_code}"
            return
        self._handle_connected(client)

    def _on_connect_v1(self, client, _userdata, _flags, rc) -> None:
        if rc != 0:
            with self._lock:
                self._connected = False
                self._last_error = f"Connect error rc={rc}"
            return
        self._handle_connected(client)

    def _on_disconnect_v2(self, _client, _userdata, _flags, reason_code, _properties) -> None:
        with self._lock:
            self._connected = False
            self._last_error = f"Disconnected ({reason_code})"

    def _on_disconnect_v1(self, _client, _userdata, rc) -> None:
        with self._lock:
            self._connected = False
            self._last_error = f"Disconnected (rc={rc})"

    def _on_message(self, _client, _userdata, msg) -> None:
        topic = msg.topic
        try:
            data = json.loads(msg.payload.decode("utf-8"))
            if not isinstance(data, dict):
                return
        except Exception:
            return

        cmd_id = str(data.get("cmd_id", ""))
        prefix = self.config.prefix

        if topic == f"{prefix}/cmd/assign_mission":
            start_id = str(data.get("start_station_id", "")).strip()
            end_id = str(data.get("end_station_id", "")).strip()
            ok, message = self._on_assign_mission(start_id, end_id)
            self._publish_ack(cmd_id, "assign_mission", ok, message)

        elif topic == f"{prefix}/cmd/confirm_delivery":
            ok, message = self._on_confirm_delivery()
            self._publish_ack(cmd_id, "confirm_delivery", ok, message)

        elif topic == f"{prefix}/cmd/estop":
            active = bool(data.get("active", True))
            ok, message = self._on_estop(active)
            self._publish_ack(cmd_id, "estop", ok, message)

        elif topic == f"{prefix}/cmd/calibrate_heading" and self._on_calibrate_heading is not None:
            ok, message = self._on_calibrate_heading(data)
            self._publish_ack(cmd_id, "calibrate_heading", ok, message)
