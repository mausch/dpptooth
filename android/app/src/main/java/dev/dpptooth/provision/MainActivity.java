package dev.dpptooth.provision;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothGatt;
import android.bluetooth.BluetoothGattCallback;
import android.bluetooth.BluetoothGattCharacteristic;
import android.bluetooth.BluetoothGattService;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothProfile;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.ParcelUuid;
import android.provider.Settings;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

public class MainActivity extends Activity {
    private static final String TAG = "DPPToothSetup";
    private static final UUID SERVICE_UUID =
            UUID.fromString("cba18bba-7c23-4b90-b5dc-a7b75f363972");
    private static final UUID URI_CHAR_UUID =
            UUID.fromString("f55eb11f-fc0d-4828-bc2d-6d60901e89cb");
    private static final int REQUEST_PERMISSIONS = 1;
    private static final int REQUEST_ENABLE_BT = 2;

    private TextView statusView;
    private Button scanButton;
    private ListView deviceList;
    private ArrayAdapter<String> listAdapter;
    private List<ScanResult> foundDevices = Collections.emptyList();
    private BluetoothLeScanner scanner;
    private ScanCallback scanCallback;
    private BluetoothGatt gatt;
    private boolean scanning = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(16);
        root.setPadding(padding, padding, padding, padding);

        statusView = new TextView(this);
        statusView.setTextSize(16f);
        statusView.setPadding(0, 0, 0, dp(12));
        root.addView(statusView);

        scanButton = new Button(this);
        scanButton.setText("Scan for DPPTooth");
        scanButton.setOnClickListener(v -> startProvisioning());
        root.addView(scanButton);

        deviceList = new ListView(this);
        listAdapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1);
        deviceList.setAdapter(listAdapter);
        deviceList.setOnItemClickListener((parent, view, position, id) -> {
            ScanResult result = deviceAt(position);
            if (result != null) {
                connectToDevice(result.getDevice());
            }
        });
        root.addView(deviceList, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.MATCH_PARENT));

        setContentView(root);
        setStatus("Tap Scan to find a nearby DPPTooth setup device.");

        WifiManager wifiManager = getSystemService(WifiManager.class);
        if (wifiManager == null || !wifiManager.isEasyConnectSupported()) {
            setStatus("This phone does not support Wi-Fi Easy Connect (DPP).");
            scanButton.setEnabled(false);
            return;
        }

        BluetoothManager bluetoothManager = getSystemService(BluetoothManager.class);
        BluetoothAdapter adapter = bluetoothManager == null ? null : bluetoothManager.getAdapter();
        scanner = adapter == null ? null : adapter.getBluetoothLeScanner();
        if (adapter == null || scanner == null) {
            setStatus("Bluetooth LE is not available on this phone.");
            scanButton.setEnabled(false);
        }
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void setStatus(String text) {
        statusView.setText(text);
        Log.i(TAG, text);
    }

    private String[] requiredPermissions() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            return new String[] {
                    Manifest.permission.BLUETOOTH_SCAN,
                    Manifest.permission.BLUETOOTH_CONNECT
            };
        }
        return new String[] { Manifest.permission.ACCESS_FINE_LOCATION };
    }

    private boolean hasPermissions() {
        for (String permission : requiredPermissions()) {
            if (checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
                return false;
            }
        }
        return true;
    }

    private void startProvisioning() {
        if (!hasPermissions()) {
            requestPermissions(requiredPermissions(), REQUEST_PERMISSIONS);
            return;
        }

        BluetoothManager bluetoothManager = getSystemService(BluetoothManager.class);
        BluetoothAdapter adapter = bluetoothManager == null ? null : bluetoothManager.getAdapter();
        if (adapter == null || scanner == null) {
            setStatus("Bluetooth is not available.");
            return;
        }
        if (!adapter.isEnabled()) {
            startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), REQUEST_ENABLE_BT);
            return;
        }
        startScan();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQUEST_PERMISSIONS) {
            if (hasPermissions()) {
                startProvisioning();
            } else {
                setStatus("Bluetooth permission is required to find the device.");
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_ENABLE_BT) {
            if (resultCode == RESULT_OK) {
                startProvisioning();
            } else {
                setStatus("Bluetooth must be enabled.");
            }
        }
    }

    private void startScan() {
        if (scanning) {
            return;
        }
        foundDevices = Collections.emptyList();
        refreshDeviceList();

        List<ScanFilter> filters = Collections.singletonList(
                new ScanFilter.Builder()
                        .setServiceUuid(new ParcelUuid(SERVICE_UUID))
                        .build());
        ScanSettings settings = new ScanSettings.Builder()
                .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
                .build();

        scanCallback = new ScanCallback() {
            @Override
            public void onScanResult(int callbackType, ScanResult result) {
                runOnUiThread(() -> addScanResult(result));
            }

            @Override
            public void onScanFailed(int errorCode) {
                runOnUiThread(() -> {
                    scanning = false;
                    setStatus("BLE scan failed (code " + errorCode + ").");
                });
            }
        };

        try {
            scanner.startScan(filters, settings, scanCallback);
            scanning = true;
            setStatus("Scanning for DPPTooth over Bluetooth...");
        } catch (SecurityException exc) {
            setStatus("Bluetooth permission is required to scan.");
        }
    }

    private void stopScan() {
        if (!scanning || scanner == null || scanCallback == null) {
            return;
        }
        try {
            scanner.stopScan(scanCallback);
        } catch (SecurityException exc) {
            Log.w(TAG, "Unable to stop scan", exc);
        }
        scanning = false;
    }

    private void addScanResult(ScanResult result) {
        BluetoothDevice device = result.getDevice();
        if (device == null || device.getAddress() == null) {
            return;
        }
        foundDevices = withDevice(foundDevices, result);
        refreshDeviceList();
        setStatus("Found " + foundDevices.size() + " device(s). Tap your DPPTooth device.");
    }

    private static List<ScanResult> withDevice(List<ScanResult> devices, ScanResult result) {
        String address = result.getDevice().getAddress();
        List<ScanResult> updated = new ArrayList<>(devices);
        for (int i = 0; i < updated.size(); i++) {
            if (address.equals(updated.get(i).getDevice().getAddress())) {
                updated.set(i, result);
                return Collections.unmodifiableList(updated);
            }
        }
        updated.add(result);
        return Collections.unmodifiableList(updated);
    }

    private ScanResult deviceAt(int position) {
        if (position < 0 || position >= foundDevices.size()) {
            return null;
        }
        return foundDevices.get(position);
    }

    private void refreshDeviceList() {
        listAdapter.clear();
        for (ScanResult result : foundDevices) {
            listAdapter.add(deviceName(result) + "\n" + result.getDevice().getAddress());
        }
        listAdapter.notifyDataSetChanged();
    }

    private String deviceName(ScanResult result) {
        String name = result.getScanRecord() == null ? null : result.getScanRecord().getDeviceName();
        if (name == null) {
            BluetoothDevice device = result.getDevice();
            name = device == null ? null : device.getName();
        }
        return name == null ? "DPPTooth device" : name;
    }

    private void connectToDevice(BluetoothDevice device) {
        stopScan();
        setStatus("Connecting to " + device.getAddress() + "...");

        try {
            gatt = device.connectGatt(this, false, new BluetoothGattCallback() {
                @Override
                public void onConnectionStateChange(BluetoothGatt gatt, int status, int newState) {
                    if (newState == BluetoothProfile.STATE_CONNECTED) {
                        runOnUiThread(() -> setStatus("Connected. Reading setup code..."));
                        gatt.discoverServices();
                    } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                        runOnUiThread(() -> setStatus("Disconnected. Scan and try again."));
                        closeGatt();
                    }
                }

                @Override
                public void onServicesDiscovered(BluetoothGatt gatt, int status) {
                    if (status != BluetoothGatt.GATT_SUCCESS) {
                        runOnUiThread(() -> setStatus("Could not read device services."));
                        closeGatt();
                        return;
                    }
                    BluetoothGattService service = gatt.getService(SERVICE_UUID);
                    BluetoothGattCharacteristic characteristic =
                            service == null ? null : service.getCharacteristic(URI_CHAR_UUID);
                    if (characteristic == null) {
                        runOnUiThread(() -> setStatus("This device has no DPP setup characteristic."));
                        closeGatt();
                        return;
                    }
                    gatt.readCharacteristic(characteristic);
                }

                @Override
                public void onCharacteristicRead(
                        BluetoothGatt gatt,
                        BluetoothGattCharacteristic characteristic,
                        int status) {
                    if (status == BluetoothGatt.GATT_SUCCESS) {
                        handleUri(characteristic.getValue());
                    } else {
                        runOnUiThread(() -> setStatus("Failed to read setup code."));
                        closeGatt();
                    }
                }

                @Override
                public void onCharacteristicRead(
                        BluetoothGatt gatt,
                        BluetoothGattCharacteristic characteristic,
                        byte[] value,
                        int status) {
                    if (status == BluetoothGatt.GATT_SUCCESS) {
                        handleUri(value);
                    } else {
                        runOnUiThread(() -> setStatus("Failed to read setup code."));
                        closeGatt();
                    }
                }
            }, BluetoothDevice.TRANSPORT_LE);
        } catch (SecurityException exc) {
            setStatus("Bluetooth permission is required to connect.");
        }
    }

    private void handleUri(byte[] value) {
        String uriString = value == null
                ? "" : new String(value, StandardCharsets.UTF_8).trim();
        runOnUiThread(() -> {
            if (!uriString.startsWith("DPP:")) {
                setStatus("Received an invalid DPP setup code.");
                closeGatt();
                return;
            }

            Intent easyConnect = new Intent(
                    Settings.ACTION_PROCESS_WIFI_EASY_CONNECT_URI,
                    Uri.parse(uriString));
            if (easyConnect.resolveActivity(getPackageManager()) == null) {
                setStatus("Wi-Fi Easy Connect settings screen was not found.");
                closeGatt();
                return;
            }

            setStatus("Choose your Wi-Fi network in the next screen.");
            closeGatt();
            try {
                startActivity(easyConnect);
            } catch (Exception exc) {
                setStatus("Could not open Wi-Fi Easy Connect: " + exc.getMessage());
            }
        });
    }

    private void closeGatt() {
        if (gatt != null) {
            try {
                gatt.disconnect();
                gatt.close();
            } catch (SecurityException exc) {
                Log.w(TAG, "Unable to close GATT", exc);
            }
            gatt = null;
        }
    }

    @Override
    protected void onDestroy() {
        stopScan();
        closeGatt();
        super.onDestroy();
    }
}
