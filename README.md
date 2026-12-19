# DPPTooth

DPPTooth provisions Wi-Fi on a headless Linux machine from an Android phone
without typing an SSID or password. It works on any Linux machine with Wi-Fi
and Bluetooth LE.

It uses Wi-Fi Easy Connect (DPP). The Linux machine runs `wpa_supplicant` as a
DPP enrollee and advertises its bootstrap URI over Bluetooth LE. The Android
app passes that URI to Android's system Wi-Fi Easy Connect screen. The user
picks a saved Wi-Fi network and confirms; Android sends the credentials to the
Linux machine, which connects and saves the network.

## How it works

1. `dpptooth-provision` asks `wpa_supplicant` to generate a DPP bootstrap URI
   and starts DPP listen mode.
2. The URI is exposed through a read-only BLE GATT characteristic.
3. The **DPPTooth Setup** app reads the URI and opens Android's Wi-Fi Easy
   Connect screen (`Settings.ACTION_PROCESS_WIFI_EASY_CONNECT_URI`).
4. The user selects a saved network and confirms. Android sends the network
   configuration to `wpa_supplicant` via DPP.
5. When the connection completes, the service saves the configuration and
   stops advertising.

## Requirements

- Linux with Wi-Fi supported by `wpa_supplicant` with DPP support
- Bluetooth LE adapter with peripheral (GATT server/advertising) support
- BlueZ (`btmgmt`), `rfkill`, `wpa_cli`
- Python 3.10+ with [`bless`](https://pypi.org/project/bless/), run via
  [`uv`](https://docs.astral.sh/uv/) or Nix
- Android 10+ phone with Wi-Fi Easy Connect support and Bluetooth LE

`wpa_supplicant` needs a writable configuration (`update_config=1` or an
equivalent imperative-network setup) and DPP processing enabled
(`dpp_config_processing=2`), plus `pmf=2` where the network requires it.

## Why a new project?

Existing tools such as [Improv Wi-Fi](https://www.improv-wifi.com/),
[BTBerryWifi](https://bluepieapps.com/Set-wifi-via-bluetooth/BTBerryWifi-Overview/),
[Remote.It r3onboard](https://github.com/remoteit/r3onboard),
[nymea-networkmanager](https://github.com/nymea/nymea-networkmanager), and
[PiSugar Wi-Fi Config](https://github.com/PiSugar/pisugar-wifi-config) provision
by sending an SSID and password from the phone or a CLI. BTBerryWifi can
reconnect a Raspberry Pi to a network already stored on the Pi, but it cannot
read saved credentials from the phone.

Other DPP work exists, including
[Microsoft Wi-Fi ZTP](https://github.com/microsoft/wifi-ztp),
`rpi-wifi-easy-connect`, [Comcast EasyConnect](https://github.com/Comcast/EasyConnect),
and ESP32 DPP enrollee examples. These use QR codes, config files, or another
device as configurator rather than a BLE bootstrap flow.

DPPTooth combines three pieces:

- a generic headless Linux DPP enrollee;
- delivery of the bootstrap URI over BLE GATT, so no display or camera is
  needed on the device;
- Android's system Wi-Fi Easy Connect UI, which shares the phone's saved
  network credentials directly.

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

The flake exports `nixosModules.default` (also `nixosModules.dpptooth`) and the
standalone `dpptooth-provision` package:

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

The module configures Bluetooth, `wpa_supplicant`, and the
`dpptooth-provision` systemd service.

### Linux without NixOS

Ensure `wpa_supplicant` and Bluetooth are running, then run the script as root
(or under systemd). With Nix flakes enabled:

```sh
sudo env PATH="$PATH" ./provision/dpptooth-provision.py
```

Or with `uv`:

```sh
sudo env PATH="$PATH" uv run --isolated provision/dpptooth-provision.py
```

Root access is needed for the `wpa_supplicant` control interface and BlueZ.
The script is configured with environment variables; defaults include
`WIFI_INTERFACE=wlan0`, `WPA_CTRL_DIR=/run/wpa_supplicant/control`,
`BLE_ADAPTER_INDEX=0`, `BLE_NAME=dpptooth-setup`,
`BOOT_GRACE_SECONDS=15`, `PROVISION_TIMEOUT_SECONDS=600`, `DPP_CHANNEL=2412`,
and `DPP_CHANNEL_LIST=81/1`. See the top of `provision/dpptooth-provision.py`
for all options.

### Raspberry Pi 3B+ / brcmfmac note

On Raspberry Pi 3B+ hardware, the `brcmfmac` driver for the BCM43455
(CYW43455) Wi-Fi chip reports `REMAIN_ON_CHANNEL_EXPIRED` on `p2p-dev-wlan0`
instead of `wlan0`. DPP listen expects that event on the same device that
requested it, so `wpa_supplicant` stops listening after the first 5-second
remain-on-channel period.

This is a driver bug, not a DPPTooth requirement; drivers that report expiry
correctly work without workarounds. The root-cause fix is a `brcmfmac` kernel
patch. The userspace workaround used by the Panelito Raspberry Pi image lives
in the [Panelito repository](https://github.com/mausch/panelito), not in this
repository.

## Repository layout

- `provision/dpptooth-provision.py` — Linux DPP enrollee and BLE GATT service
- `android/` — Android companion app
- `nix/` — Nix package and NixOS module
