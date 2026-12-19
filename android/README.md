# DPPTooth Setup (Android)

Small companion app for provisioning a headless Linux machine over Bluetooth LE
using Android's Wi-Fi Easy Connect (DPP) flow.

## Build

Open the `android/` directory in Android Studio, build with Gradle 8.9+ and
Android SDK 35, or build the debug-signed APK from the repository root:

```
nix build .#android-apk
adb install result/dpptooth-setup.apk
```

## Usage

1. Power on the Linux machine without an existing Wi-Fi connection.
2. Open **DPPTooth Setup** on an Android 10+ phone with Bluetooth enabled.
3. Tap **Scan for DPPTooth**, select the `dpptooth-setup` device.
4. Android's Wi-Fi Easy Connect screen opens. Select the saved Wi-Fi network
   to share and confirm.

No SSID or Wi-Fi password is entered in this app.
