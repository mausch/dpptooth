#!/usr/bin/env nix
#! nix shell --inputs-from . nixpkgs#uv --command uv run --script --isolated --locked --quiet
"""Provision Wi-Fi using Wi-Fi Easy Connect (DPP) over BLE.

The Linux machine acts as a DPP enrollee.  wpa_supplicant generates an ephemeral
bootstrap URI; this service exposes that URI through a small read-only BLE
GATT characteristic so an Android phone can launch the system Wi-Fi Easy
Connect flow without a display or keyboard.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
import time
from pathlib import Path

from bless import (  # type: ignore
    BlessGATTCharacteristic,
    BlessServer,
    GATTAttributePermissions,
    GATTCharacteristicProperties,
)

WIFI_INTERFACE = os.environ.get("WIFI_INTERFACE", "wlan0")
WPA_CLI = os.environ.get("WPA_CLI", "wpa_cli")
WPA_CTRL_DIR = os.environ.get("WPA_CTRL_DIR", "/run/wpa_supplicant/control")
BT_MGMT = os.environ.get("BT_MGMT", "btmgmt")
BT_RFKILL = os.environ.get("BT_RFKILL", "rfkill")
BLE_ADAPTER_INDEX = os.environ.get("BLE_ADAPTER_INDEX", "0")

BLE_NAME = os.environ.get("BLE_NAME", "dpptooth-setup")
# Must match android/app/src/main/java/dev/dpptooth/provision/MainActivity.java
SERVICE_UUID = os.environ.get("BLE_SERVICE_UUID", "cba18bba-7c23-4b90-b5dc-a7b75f363972")
URI_CHAR_UUID = os.environ.get("BLE_URI_CHAR_UUID", "f55eb11f-fc0d-4828-bc2d-6d60901e89cb")

BOOT_GRACE_SECONDS = float(os.environ.get("BOOT_GRACE_SECONDS", "15"))
PROVISION_TIMEOUT_SECONDS = float(os.environ.get("PROVISION_TIMEOUT_SECONDS", "600"))
DPP_CHANNEL = os.environ.get("DPP_CHANNEL", "2412")
DPP_CHANNEL_LIST = os.environ.get("DPP_CHANNEL_LIST", "81/1")
POLL_INTERVAL_SECONDS = 2.0

LOGGER = logging.getLogger("dpptooth-provision")


class ProvisionError(RuntimeError):
    pass


def run_wpa_cli(*args: str, timeout: float = 10.0) -> tuple[int, str]:
    command = [WPA_CLI, "-p", WPA_CTRL_DIR, "-i", WIFI_INTERFACE, *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ProvisionError(f"wpa_cli not found: {WPA_CLI}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProvisionError(f"wpa_cli {' '.join(args)} timed out") from exc

    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    LOGGER.debug("wpa_cli %s -> rc=%s: %s", " ".join(args), result.returncode, output)
    return result.returncode, output


def output_lines(output: str) -> list[str]:
    return [
        line.strip()
        for line in output.splitlines()
        if line.strip() and not line.strip().startswith("Selected interface")
    ]


def status_fields() -> dict[str, str]:
    rc, output = run_wpa_cli("status")
    if rc != 0:
        return {}
    fields: dict[str, str] = {}
    for line in output_lines(output):
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip()
    return fields


def is_connected() -> bool:
    return status_fields().get("wpa_state") == "COMPLETED"


def wait_for_wpa_supplicant(timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = "no response from wpa_supplicant"
    while time.monotonic() < deadline:
        try:
            rc, output = run_wpa_cli("status", timeout=5.0)
            if rc == 0 and any(line.startswith("wpa_state=") for line in output_lines(output)):
                return
            last_error = output or f"rc={rc}"
        except ProvisionError as exc:
            last_error = str(exc)
        time.sleep(1.0)
    raise ProvisionError(f"wpa_supplicant control interface not ready: {last_error}")


def wait_for_existing_network(timeout: float, stop_event: asyncio.Event) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not stop_event.is_set():
        if is_connected():
            return True
        time.sleep(1.0)
    return is_connected()


def wifi_mac() -> str:
    address_path = Path(f"/sys/class/net/{WIFI_INTERFACE}/address")
    try:
        mac = address_path.read_text().strip().replace(":", "").lower()
    except OSError as exc:
        raise ProvisionError(f"could not read MAC address from {address_path}") from exc
    if len(mac) != 12 or any(c not in "0123456789abcdef" for c in mac):
        raise ProvisionError(f"invalid MAC address {mac!r} from {address_path}")
    return mac


def run_btmgmt(*args: str, timeout: float = 10.0) -> tuple[int, str]:
    command = [BT_MGMT, "--index", BLE_ADAPTER_INDEX, *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ProvisionError(f"btmgmt not found: {BT_MGMT}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProvisionError(f"btmgmt {' '.join(args)} timed out") from exc

    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    LOGGER.debug("btmgmt %s -> rc=%s: %s", " ".join(args), result.returncode, output)
    return result.returncode, output


def bluetooth_settings() -> set[str] | None:
    rc, output = run_btmgmt("info", timeout=5.0)
    if rc != 0:
        return None
    for line in output.splitlines():
        marker = "current settings:"
        if marker in line:
            return set(line.split(marker, 1)[1].split())
    return None


def ensure_bluetooth_ready(timeout: float = 30.0) -> None:
    try:
        subprocess.run(
            [BT_RFKILL, "unblock", "bluetooth"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        LOGGER.debug("Could not run rfkill unblock bluetooth", exc_info=True)

    deadline = time.monotonic() + timeout
    last_settings: set[str] | None = None
    while time.monotonic() < deadline:
        try:
            settings = bluetooth_settings()
        except ProvisionError as exc:
            LOGGER.debug("Waiting for Bluetooth adapter: %s", exc)
            settings = None

        if settings is not None:
            last_settings = settings
            if {"powered", "le"} <= settings:
                LOGGER.info("Bluetooth adapter %s is powered with LE enabled", BLE_ADAPTER_INDEX)
                return

            # BlueZ may still be enabling the controller, or AutoEnable/SetLE
            # may not have completed. Explicitly request the missing modes;
            # the kernel rejects advertising with MGMT_STATUS_REJECTED while
            # the LE setting is off.
            if "powered" not in settings:
                try:
                    run_btmgmt("power", "on")
                except ProvisionError as exc:
                    LOGGER.debug("btmgmt power on failed: %s", exc)
            if "le" not in settings:
                try:
                    run_btmgmt("le", "on")
                except ProvisionError as exc:
                    LOGGER.debug("btmgmt le on failed: %s", exc)

        time.sleep(1.0)

    raise ProvisionError(
        "Bluetooth adapter is not ready for BLE advertising "
        f"(last current settings: {sorted(last_settings) if last_settings else None})"
    )


def start_dpp() -> tuple[str, str]:
    mac = wifi_mac()
    rc, output = run_wpa_cli(
        "dpp_bootstrap_gen",
        "type=qrcode",
        f"mac={mac}",
        f"chan={DPP_CHANNEL_LIST}",
        timeout=15.0,
    )
    lines = output_lines(output)
    if rc != 0 or not lines or any("FAIL" in line for line in lines):
        raise ProvisionError(f"dpp_bootstrap_gen failed: {output}")

    bootstrap_id = next((line for line in reversed(lines) if line.isdigit()), None)
    if bootstrap_id is None:
        raise ProvisionError(
            f"could not determine DPP bootstrap id from dpp_bootstrap_gen output: {output}"
        )

    rc, output = run_wpa_cli("dpp_bootstrap_get_uri", bootstrap_id, timeout=15.0)
    uri = next(
        (line for line in output_lines(output) if line.upper().startswith("DPP:")),
        None,
    )
    if rc != 0 or uri is None:
        raise ProvisionError(f"dpp_bootstrap_get_uri failed: {output}")

    rc, output = run_wpa_cli("dpp_listen", DPP_CHANNEL, timeout=15.0)
    lines = output_lines(output)
    if rc != 0 or not any(line == "OK" for line in lines):
        raise ProvisionError(f"dpp_listen failed: {output}")

    LOGGER.info("DPP bootstrap id %s listening on %s Hz", bootstrap_id, DPP_CHANNEL)
    LOGGER.info("DPP bootstrap URI: %s", uri)
    return bootstrap_id, uri


def stop_dpp(bootstrap_id: str | None) -> None:
    for args in (
        ("dpp_stop_listen",),
        ("dpp_bootstrap_remove", bootstrap_id) if bootstrap_id else None,
    ):
        if args is None:
            continue
        try:
            run_wpa_cli(*args, timeout=5.0)
        except ProvisionError:
            LOGGER.debug("Ignoring cleanup error for dpp command %s", args, exc_info=True)


def save_config() -> None:
    try:
        rc, output = run_wpa_cli("save_config", timeout=10.0)
        if rc != 0 or any("FAIL" in line for line in output_lines(output)):
            LOGGER.warning("wpa_cli save_config failed: %s", output)
        else:
            LOGGER.info("Saved provisioned network to wpa_supplicant config")
    except ProvisionError:
        LOGGER.exception("Failed to save wpa_supplicant config")


async def advertise_uri(
    uri: str,
    stop_event: asyncio.Event,
    timeout: float,
) -> bool:
    loop = asyncio.get_running_loop()

    def read_request(characteristic: BlessGATTCharacteristic) -> bytearray:
        LOGGER.debug("BLE read request for characteristic %s", characteristic.uuid)
        return characteristic.value if characteristic.value is not None else bytearray()

    def write_request(characteristic: BlessGATTCharacteristic, value: object) -> None:
        LOGGER.debug("Ignoring BLE write to %s", characteristic.uuid)

    server = BlessServer(name=BLE_NAME, loop=loop)
    # Bless 0.3.0 ignores callback kwargs in BaseBlessServer.__init__, so set
    # the handler properties directly.
    server.read_request_func = read_request
    server.write_request_func = write_request

    gatt = {
        SERVICE_UUID: {
            URI_CHAR_UUID: {
                "Properties": GATTCharacteristicProperties.read,
                "Permissions": GATTAttributePermissions.readable,
                "Value": bytearray(uri.encode("utf-8")),
            }
        }
    }

    await server.add_gatt(gatt)
    if not await server.start():
        raise ProvisionError("failed to start BLE GATT server")

    LOGGER.info(
        "Advertising BLE service %s as %s; connect with the DPPTooth Setup app",
        SERVICE_UUID,
        BLE_NAME,
    )

    try:
        deadline = loop.time() + timeout
        while loop.time() < deadline and not stop_event.is_set():
            if is_connected():
                LOGGER.info("Wi-Fi connection established")
                return True
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

        if stop_event.is_set():
            LOGGER.info("Stopping provisioning after signal")
        else:
            LOGGER.warning("Provisioning window expired after %s seconds", timeout)
        return is_connected()
    finally:
        try:
            await server.stop()
            LOGGER.info("Stopped BLE advertising")
        except Exception:
            LOGGER.exception("Error while stopping BLE server")


async def async_main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop_event.set)
        except NotImplementedError:
            pass

    wait_for_wpa_supplicant()

    if is_connected():
        LOGGER.info("Already connected to %s; provisioning not needed", WIFI_INTERFACE)
        return

    LOGGER.info("Waiting %ss for an existing network", BOOT_GRACE_SECONDS)
    if wait_for_existing_network(BOOT_GRACE_SECONDS, stop_event):
        LOGGER.info("Existing network reconnected; provisioning not needed")
        return
    if stop_event.is_set():
        return

    bootstrap_id: str | None = None
    try:
        ensure_bluetooth_ready()
        bootstrap_id, uri = start_dpp()
        provisioned = await advertise_uri(uri, stop_event, PROVISION_TIMEOUT_SECONDS)
        if provisioned:
            save_config()
    finally:
        stop_dpp(bootstrap_id)


def main() -> int:
    try:
        asyncio.run(async_main())
        return 0
    except ProvisionError as exc:
        logging.getLogger("dpptooth-provision").error("Provisioning failed: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
