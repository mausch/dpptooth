# DPPTooth

DPPTooth provisions Wi-Fi on a headless Linux machine from an Android phone with
a few taps and without typing an SSID or password.

It uses Wi-Fi Easy Connect (DPP): the Linux machine runs `wpa_supplicant` as a
DPP enrollee and advertises its bootstrap URI over Bluetooth LE. The Android
companion app reads that URI and hands it to Android's system Wi-Fi Easy Connect
screen. The user selects a saved Wi-Fi network and confirms; Android securely
transfers the credentials to the Linux machine, which then connects and saves
the network.

The same approach works on any Linux machine with Wi-Fi and Bluetooth LE, not
just Raspberry Pi hardware.

## Why a new project?

We considered the following existing projects. They all solve headless Wi-Fi
provisioning, but none supports provisioning from the phone's saved Wi-Fi
credentials without entering the password.

| Project | How it provisions | Password typed? |
| --- | --- | --- |
| [Improv Wi-Fi](https://www.improv-wifi.com/) (open standard) | Client sends SSID + password over BLE or serial | Yes |
| [BTBerryWifi](https://bluepieapps.com/Set-wifi-via-bluetooth/BTBerryWifi-Overview/) | BLE app sends SSID + password for unknown networks; can tap a network already stored on the Pi | Yes for a new network; no for reconnecting to a network the Pi already knows |
| [Remote.It r3onboard](https://github.com/remoteit/r3onboard) | BLE `WIFI_CONNECT` command with `ssid` + `password` | Yes |
| [nymea-networkmanager](https://github.com/nymea/nymea-networkmanager) / [nymea:app](https://github.com/nymea/berrylan) / BerryLan | BLE `Connect` command with SSID + password | Yes |
| [PiSugar Wi-Fi Config](https://github.com/PiSugar/pisugar-wifi-config) | BLE message with SSID/password (WPA-PSK only) | Yes |
| Generic BLE apps (nRF Connect, LightBlue) | Raw GATT access; no DPP/Saved-network flow | Yes/manual |
| [mrmarble/improv-wifi](https://github.com/mrmarble/improv-wifi) | Go CLI speaking Improv | Yes |
| [improv-wifi crate](https://crates.io/crates/improv-wifi) | Improv BLE peripheral for Linux | Yes |
| [Mimoja/pyImprov](https://github.com/Mimoja/pyImprov) | Python Improv server | Yes |
| [bbangert/improv](https://github.com/bbangert/improv) | Elixir/Nerves Improv over BLE | Yes |
| [Sang.ImprovWifi](https://github.com/sangyuxiaowu/Sang.ImprovWifi) | .NET Improv protocol implementation | Yes |
| [improv-wifi/sdk-cpp](https://github.com/improv-wifi/sdk-cpp) | C++ Improv SDK (used by ESPHome) | Yes |

BTBerryWifi can reconnect a Pi to a network that is already in its own
`wpa_supplicant` config with a tap, but it cannot pull a saved network credential
from the phone and it asks for a password for a new network. The other projects
use the credential-push model: the phone or CLI supplies an SSID and password.

Wi-Fi Easy Connect itself is a standard and Android has supported it since
Android 10. Other DPP work exists, including:

- [Microsoft Wi-Fi ZTP](https://github.com/microsoft/wifi-ztp) — archived; DPP
  bootstrap information comes from Azure DPS or a config file, not a BLE setup
  flow
- `rpi-wifi-easy-connect` Python package — archived; renders a DPP URI as a QR
  code
- [Comcast EasyConnect](https://github.com/Comcast/EasyConnect) — QR scanning
  with a second Pi acting as configurator
- ESP32 DPP enrollee examples

DPPTooth's focus is the combination of:

- a generic headless Linux DPP enrollee;
- delivery of the bootstrap URI over BLE GATT so no display or camera is needed
  on the device;
- Android's system Wi-Fi Easy Connect UI, which shares the phone's saved
  network credentials directly.

## How it works

1. `dpptooth-provision` on the Linux machine asks `wpa_supplicant` to generate an
   ephemeral DPP bootstrap URI and starts DPP listen mode.
2. The URI is exposed through a read-only BLE GATT characteristic.
3. The Android **DPPTooth Setup** app scans for that GATT service, connects,
   reads the URI, and launches Android's system Wi-Fi Easy Connect screen with
   `Settings.ACTION_PROCESS_WIFI_EASY_CONNECT_URI`.
4. The user picks a saved network and confirms. Android authenticates with DPP
   and sends the network configuration to `wpa_supplicant`.
5. Once `wpa_supplicant` reports a completed connection, the service saves the
   network configuration and stops advertising.

## Requirements

- Linux with a Wi-Fi interface supported by `wpa_supplicant` with DPP support
- Bluetooth LE adapter with peripheral (GATT server/advertising) support
- BlueZ (`btmgmt`), `rfkill`, `wpa_cli`
- Python 3.10+ with [`bless`](https://pypi.org/project/bless/), run via
  [`uv`](https://docs.astral.sh/uv/) or Nix
- Android 10+ phone with Wi-Fi Easy Connect support and Bluetooth LE

The default DPP listen channel is 2412 MHz (`DPP_CHANNEL`), with bootstrap
channel list `81/1` (`DPP_CHANNEL_LIST`). The service uses `/run/wpa_supplicant/control`
and `wlan0` by default; see the environment variables at the top of
`provision/dpptooth-provision.py`.

`wpa_supplicant` needs a writable configuration (`update_config=1` or an
equivalent imperative-network setup) and DPP processing enabled
(`dpp_config_processing=2`), plus `pmf=2` where required by the network.

## Building and running

### Android app

```
nix build .#android-apk
adb install result/dpptooth-setup.apk
```

You can also open `android/` in Android Studio with Gradle 8.9+ and SDK 35.

Usage:

1. Power on the Linux machine without an existing Wi-Fi connection.
2. Open **DPPTooth Setup** on the phone.
3. Tap **Scan for DPPTooth** and select the `dpptooth-setup` device.
4. Select the saved Wi-Fi network to share and confirm in Android's Wi-Fi Easy
   Connect screen.

No SSID or password is entered in the app.

### Linux service with NixOS

The flake exports `nixosModules.default` (also `nixosModules.dpptooth`):

```nix
{
  inputs.dpptooth.url = "github:mausch/dpptooth";
  # ...
  modules = [
    dpptooth.nixosModules.default
    {
      services.dpptooth.enable = true;
      # services.dpptooth.interface = "wlan0";
      # services.dpptooth.bleName = "dpptooth-setup";
    }
  ];
}
```

The module configures Bluetooth, `wpa_supplicant` and the
`dpptooth-provision` systemd service. The flake also exposes the standalone
provisioning package as `packages.<system>.dpptooth-provision`.

### Linux service without NixOS

Ensure `wpa_supplicant` and Bluetooth are running, then run the script as root
(or under systemd). With Nix flakes enabled, run it directly:

```sh
sudo env PATH="$PATH" ./provision/dpptooth-provision.py
```

If `uv` is installed, run it with `uv` instead:

```sh
sudo env PATH="$PATH" uv run --isolated provision/dpptooth-provision.py
```

Root access is needed for the `wpa_supplicant` control interface and BlueZ.

The script reads configuration from environment variables; the defaults are
`WIFI_INTERFACE=wlan0`, `WPA_CTRL_DIR=/run/wpa_supplicant/control`,
`BLE_ADAPTER_INDEX=0`, `BLE_NAME=dpptooth-setup`, `BOOT_GRACE_SECONDS=15`,
`PROVISION_TIMEOUT_SECONDS=600`, `DPP_CHANNEL=2412`, and
`DPP_CHANNEL_LIST=81/1`.

### Raspberry Pi 3B+ / brcmfmac note

DPP listen relies on repeated Wi-Fi remain-on-channel requests and expects the
driver to report `REMAIN_ON_CHANNEL_EXPIRED` on the same wireless device that
requested it. On Raspberry Pi 3B+ hardware the `brcmfmac` driver for the
Broadcom/Cypress BCM43455 (CYW43455) Wi-Fi chip reports that expiry on
`p2p-dev-wlan0` instead of `wlan0`, so `wpa_supplicant`'s DPP listen stops after
the first 5-second remain-on-channel period.

This is a driver bug, not a DPPTooth requirement. Drivers that report expiry
correctly work without any workaround. The root-cause fix is a `brcmfmac` kernel
patch, and the `wpa_supplicant` userspace workaround used by the Panelito
Raspberry Pi image lives in the [Panelito repository](https://github.com/mausch/panelito),
not in this repository.

## Repository layout

- `provision/dpptooth-provision.py` — Linux DPP enrollee and BLE GATT service
- `android/` — Android companion app
- `nix/` — Nix package and NixOS module
