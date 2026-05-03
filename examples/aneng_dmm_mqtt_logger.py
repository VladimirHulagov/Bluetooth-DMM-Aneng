#!/usr/bin/env python3
"""
MQTT Logger for Bluetooth DMM (Aneng / Zotec / BSIDE).

Reads measurements from a BLE multimeter and publishes them to an MQTT broker.
Configuration is loaded from a YAML file.

Usage:
    python mqtt_logger.py                     # uses config.yaml in the same directory
    python mqtt_logger.py -c /path/to/cfg.yaml
"""

import argparse
import asyncio
import json
import logging
import os
import signal
import ssl
import sys
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml

from aneng_dmm import DMMClient

logger = logging.getLogger("mqtt_logger")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "mqtt": {
        "broker": "localhost",
        "port": 1883,
        "username": "",
        "password": "",
        "client_id": "dmm-logger",
        "topic_prefix": "dmm",
        "keepalive": 60,
        "qos": 1,
        "retain": True,
        "tls": {
            "enabled": False,
            "ca_certs": "/etc/ssl/certs/ca-certificates.crt",
            "certfile": "",
            "keyfile": "",
        },
    },
    "dmm": {
        "address": "",
        "name": "Bluetooth DMM",
        "scan_timeout": 20,
    },
    "logging": {
        "level": "INFO",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge *override* into *base*, returning a new dict."""
    result = base.copy()
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result


def load_config(path: str) -> dict:
    with open(path, "r") as f:
        user_cfg = yaml.safe_load(f) or {}
    cfg = _deep_merge(DEFAULT_CONFIG, user_cfg)
    return cfg


# ---------------------------------------------------------------------------
# MQTT
# ---------------------------------------------------------------------------


class MQTTPublisher:
    """Thin wrapper around paho-mqtt with TLS / Let's Encrypt support."""

    def __init__(self, cfg: dict):
        self._cfg = cfg
        mcfg = cfg["mqtt"]

        self._prefix = mcfg["topic_prefix"].rstrip("/")
        self._qos = mcfg["qos"]
        self._retain = mcfg["retain"]

        # Support both paho-mqtt v1.x and v2.x
        client_kwargs = dict(
            client_id=mcfg["client_id"],
            protocol=mqtt.MQTTv311,
        )
        if hasattr(mqtt, "CallbackAPIVersion"):
            # paho-mqtt >= 2.0
            client_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION2
        self._client = mqtt.Client(**client_kwargs)

        # Auth
        if mcfg["username"]:
            self._client.username_pw_set(mcfg["username"], mcfg["password"])

        # TLS
        tls = mcfg["tls"]
        if tls["enabled"]:
            ctx = ssl.create_default_context(cafile=tls["ca_certs"] or None)
            if tls["certfile"]:
                ctx.load_cert_chain(
                    certfile=tls["certfile"],
                    keyfile=tls["keyfile"] or None,
                )
            self._client.tls_set_context(ctx)

        # Callbacks
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect

        self._connected = False

    # -- paho callbacks --

    def _on_connect(self, client, userdata, flags, *args):
        # v1.x: (client, userdata, flags, rc)
        # v2.x: (client, userdata, flags, rc, properties)
        rc = args[0] if args else 0
        if rc == 0:
            logger.info(
                "MQTT connected to %s:%s",
                self._cfg["mqtt"]["broker"],
                self._cfg["mqtt"]["port"],
            )
            self._connected = True
            # Publish online status
            self._client.publish(
                f"{self._prefix}/status",
                "online",
                qos=self._qos,
                retain=True,
            )
        else:
            logger.error("MQTT connection failed, rc=%s", rc)

    def _on_disconnect(self, client, userdata, *args):
        # v1.x: (client, userdata, rc)
        # v2.x: (client, userdata, flags, rc, properties)
        rc = args[0] if args else 0
        self._connected = False
        if rc != 0:
            logger.warning("MQTT unexpected disconnect (rc=%s), will reconnect", rc)

    # -- public API --

    def connect(self):
        mcfg = self._cfg["mqtt"]
        # Set LWT (Last Will and Testament) — broker publishes this if we disappear
        self._client.will_set(
            f"{self._prefix}/status",
            "offline",
            qos=self._qos,
            retain=True,
        )
        self._client.connect(
            mcfg["broker"],
            port=mcfg["port"],
            keepalive=mcfg["keepalive"],
        )
        self._client.loop_start()

    def disconnect(self):
        self._client.publish(
            f"{self._prefix}/status",
            "offline",
            qos=self._qos,
            retain=True,
        )
        self._client.loop_stop()
        self._client.disconnect()
        logger.info("MQTT disconnected")

    @staticmethod
    def _extract_unit(icons: list[str]) -> str:
        """Extract measurement unit from the icon list.

        Combines multiplier prefixes (K, M, m, u, n) with base units
        (V, A, ohm, F, Hz, ºC, ºF, %) into a single unit string.
        """
        # Base units (order matters — check compound first)
        base_units = {
            "ohm": "Ohm",
            "V": "V",
            "A": "A",
            "F": "F",
            "Hz": "Hz",
            "ºC": "°C",
            "ºF": "°F",
            "%": "%",
        }
        # Multiplier prefixes encoded in icon names like "K(ohm)", "m(V)"
        prefix_map = {
            "M": "M",
            "K": "k",
            "m": "m",
            "u": "µ",
            "n": "n",
            "NANO": "n",
        }

        found_base = ""
        found_prefix = ""

        for icon in icons:
            icon = icon.strip()
            if not icon:
                continue

            # Check for prefixed forms like "K(ohm)", "m(V)", "u(F)", "u(A)"
            for pfx, pfx_symbol in prefix_map.items():
                for base_raw, base_symbol in base_units.items():
                    if icon == f"{pfx}({base_raw})":
                        found_prefix = pfx_symbol
                        found_base = base_symbol
                        break
                if found_base:
                    break

            if found_base:
                continue

            # Check for plain base units
            for base_raw, base_symbol in base_units.items():
                if icon == base_raw:
                    found_base = base_symbol
                    break

            # Check for standalone multiplier prefix (e.g. icon "u" with "A")
            if icon in prefix_map and not found_prefix:
                found_prefix = prefix_map[icon]

        return f"{found_prefix}{found_base}"

    def publish_measurement(self, data: dict):
        """Publish a decoded DMM measurement dict to MQTT topics.

        Publishes to:
            <prefix>/json      — Telegraf-compatible flat JSON payload
            <prefix>/display   — numeric display value
            <prefix>/icons     — comma-separated icon list
            <prefix>/typeID    — protocol type
        """
        if not self._connected:
            logger.warning("MQTT not connected, dropping measurement")
            return

        prefix = self._prefix

        display = data.get("display")
        icons = data.get("icons", [])
        type_id = data.get("typeID", "")
        value_type = data.get("value_type", "")

        # Build a flat, Telegraf-friendly JSON payload
        # (no nested objects or arrays — Telegraf json parser can't handle them)
        unit = self._extract_unit(icons)
        mode_flags = [
            i.strip()
            for i in icons
            if i.strip()
            and i.strip()
            not in (
                "V",
                "A",
                "F",
                "Hz",
                "ohm",
                "ºC",
                "ºF",
                "%",
            )
            and "(" not in i
            and i.strip()
            not in (
                "u",
                "n",
                "m",
                "M",
                "K",
                "NANO",
            )
        ]

        flat_payload = {
            "display": display,
            "unit": unit,
            "mode": ",".join(mode_flags) if mode_flags else "",
            "ac_dc": "AC" if "AC" in icons else ("DC" if "DC" in icons else ""),
            "typeID": type_id,
            "value_type": value_type,
            "icons": ",".join(i.strip() for i in icons if i.strip()),
        }

        payload = json.dumps(flat_payload, ensure_ascii=False)
        self._client.publish(
            f"{prefix}/json", payload, qos=self._qos, retain=self._retain
        )

        # Individual topics (kept for backward compatibility)
        if display is not None:
            self._client.publish(
                f"{prefix}/display", str(display), qos=self._qos, retain=self._retain
            )

        if icons:
            self._client.publish(
                f"{prefix}/icons",
                ",".join(icons),
                qos=self._qos,
                retain=self._retain,
            )

        if type_id:
            self._client.publish(
                f"{prefix}/typeID", type_id, qos=self._qos, retain=self._retain
            )

        logger.debug("Published: %s = %s %s (unit=%s)", prefix, display, icons, unit)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def run(cfg: dict):
    mqtt_pub = MQTTPublisher(cfg)
    mqtt_pub.connect()

    dmm_cfg = cfg["dmm"]
    address = dmm_cfg["address"] or None
    name = dmm_cfg["name"]

    stop_event = asyncio.Event()

    # Handle graceful shutdown
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    def on_data(data: dict):
        display = data.get("display")
        icons = data.get("icons", [])
        logger.info("DMM: %s %s", display, " ".join(icons))
        mqtt_pub.publish_measurement(data)

    try:
        async with DMMClient(address=address, name=name) as client:
            client.register_callback(on_data)
            await client.start_listening()
            logger.info("Listening for DMM measurements... (Ctrl+C to stop)")
            await stop_event.wait()
            logger.info("Shutting down...")
    except asyncio.CancelledError:
        logger.info("Shutting down (cancelled)...")
    except Exception:
        logger.exception("Fatal error")
    finally:
        mqtt_pub.disconnect()


def main():
    parser = argparse.ArgumentParser(description="MQTT Logger for Bluetooth DMM")
    parser.add_argument(
        "-c",
        "--config",
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml"),
        help="Path to YAML config file (default: config.yaml in script directory)",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)

    log_level = cfg["logging"]["level"].upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    logger.info("Config loaded from %s", args.config)
    logger.info(
        "MQTT broker: %s:%s  prefix: %s  TLS: %s",
        cfg["mqtt"]["broker"],
        cfg["mqtt"]["port"],
        cfg["mqtt"]["topic_prefix"],
        cfg["mqtt"]["tls"]["enabled"],
    )

    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        logger.info("Interrupted by user (Ctrl+C)")


if __name__ == "__main__":
    main()
