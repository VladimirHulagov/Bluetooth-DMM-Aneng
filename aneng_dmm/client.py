import asyncio
import logging
from typing import Optional, Callable, List, Any
from bleak import BleakScanner, BleakClient
from .decoder import decode

logger = logging.getLogger(__name__)

DEFAULT_NAME = "Bluetooth DMM"
DMM_UUID = "0000fff4-0000-1000-8000-00805f9b34fb"


class DMMClient:
    def __init__(self, address: Optional[str] = None, name: str = DEFAULT_NAME):
        """
        Initialize the DMM Client.

        Args:
            address: The MAC address of the device (optional).
                     If not provided, scan() or connect() will search by name.
            name: The BLE device name to search for (default: "Bluetooth DMM").
        """
        self.address = address
        self.name = name
        self.client: Optional[BleakClient] = None
        self._callbacks: List[Callable[[dict], None]] = []
        self._is_listening = False

    def register_callback(self, callback: Callable[[dict], None]):
        """Register a callback to receive decoded data."""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[dict], None]):
        """Remove a registered callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    async def scan(self, timeout: float = 20.0) -> Optional[str]:
        """
        Scan for the device by name and return its address.
        Updates self.address if found.
        """
        logger.info(f"Scanning for device with name: {self.name}")
        device = await BleakScanner.find_device_by_filter(
            lambda d, ad: d.name == self.name, timeout=timeout
        )
        if device:
            self.address = device.address
            logger.info(f"Found {self.name} at {self.address}")
            return self.address
        return None

    async def connect(self, timeout: float = 20.0):
        """
        Connect to the device. Scans if address is missing.
        """
        if not self.address:
            found = await self.scan(timeout)
            if not found:
                raise Exception(f"Device '{self.name}' not found")

        logger.info(f"Connecting to {self.address}...")
        self.client = BleakClient(
            self.address, disconnected_callback=self._on_disconnect
        )
        await self.client.connect()
        logger.info("Connected")

    async def start_listening(self):
        """Start receiving notifications from the multimeter."""
        if not self.client or not self.client.is_connected:
            await self.connect()

        if not self._is_listening:
            await self.client.start_notify(DMM_UUID, self._notification_handler)
            self._is_listening = True
            logger.info("Started listening")

    async def stop_listening(self):
        """Stop receiving notifications."""
        if self.client and self.client.is_connected and self._is_listening:
            await self.client.stop_notify(DMM_UUID)
            self._is_listening = False
            logger.info("Stopped listening")

    async def disconnect(self):
        """Disconnect from the device."""
        if self.client:
            if self._is_listening:
                try:
                    await self.stop_listening()
                except Exception as e:
                    logger.warning(
                        f"Error stopping notifications during disconnect: {e}"
                    )

            await self.client.disconnect()
            self.client = None

    def _on_disconnect(self, client: BleakClient):
        logger.warning("Disconnected from device")
        self._is_listening = False

    def _notification_handler(self, sender: Any, data: bytearray):
        """Handle raw BLE data, decode it, and notify callbacks."""
        logger.debug(f"Raw BLE packet ({len(data)} bytes): {data.hex(' ')}")
        try:
            decoded = decode(data)
            if not decoded:
                logger.warning(
                    f"Decode returned empty dict, raw data ({len(data)} bytes): {data.hex(' ')}"
                )
                return
            logger.debug(f"Decoded: {decoded}")
            for cb in self._callbacks:
                try:
                    cb(decoded)
                except Exception as e:
                    logger.error(f"Error in user callback: {e}")
        except Exception as e:
            logger.error(f"Error decoding data: {e}")

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.disconnect()
