{ config, lib, pkgs, ... }:

let
  cfg = config.services.dpptooth;
  defaultPackage = import ./package.nix {
    inherit pkgs;
    src = ../provision;
  };
in
{
  options.services.dpptooth = {
    enable = lib.mkEnableOption "DPPTooth Wi-Fi Easy Connect (DPP) provisioning over BLE";

    package = lib.mkOption {
      type = lib.types.package;
      default = defaultPackage;
      description = "DPPTooth provisioning package to run.";
    };

    interface = lib.mkOption {
      type = lib.types.str;
      default = "wlan0";
      description = "Wireless interface to provision.";
    };

    bleName = lib.mkOption {
      type = lib.types.str;
      default = "dpptooth-setup";
      description = "Bluetooth LE advertising name.";
    };

    bleAdapterIndex = lib.mkOption {
      type = lib.types.str;
      default = "0";
      description = "Bluetooth adapter index passed to btmgmt.";
    };

    timeoutSeconds = lib.mkOption {
      type = lib.types.int;
      default = 600;
      description = "How long to advertise and wait for provisioning.";
    };

    bootGraceSeconds = lib.mkOption {
      type = lib.types.int;
      default = 15;
      description = "How long to wait for an existing Wi-Fi connection before provisioning.";
    };

    wpaCtrlDir = lib.mkOption {
      type = lib.types.str;
      default = "/run/wpa_supplicant/control";
      description = "wpa_supplicant control interface directory.";
    };
  };

  config = lib.mkIf cfg.enable {
    hardware.bluetooth.enable = true;
    hardware.bluetooth.powerOnBoot = true;

    networking.wireless = {
      enable = true;
      interfaces = [ cfg.interface ];
      # Keep the wpa_supplicant config writable so DPP provisioning can save
      # the network it receives.
      userControlled = true;
      allowAuxiliaryImperativeNetworks = true;
      dbusControlled = false;
      extraConfig = ''
        pmf=2
        dpp_config_processing=2
      '';
    };

    systemd.services.dpptooth-provision = {
      description = "DPPTooth Wi-Fi Easy Connect (DPP) provisioning over BLE";
      wantedBy = [ "multi-user.target" ];
      after = [ "bluetooth.service" "wpa_supplicant-${cfg.interface}.service" ];
      wants = [ "bluetooth.service" "wpa_supplicant-${cfg.interface}.service" ];
      environment = {
        WIFI_INTERFACE = cfg.interface;
        WPA_CLI = "${pkgs.wpa_supplicant}/bin/wpa_cli";
        WPA_CTRL_DIR = cfg.wpaCtrlDir;
        BT_MGMT = "${pkgs.bluez}/bin/btmgmt";
        BT_RFKILL = "${pkgs.util-linux}/bin/rfkill";
        BLE_ADAPTER_INDEX = cfg.bleAdapterIndex;
        BLE_NAME = cfg.bleName;
        BOOT_GRACE_SECONDS = toString cfg.bootGraceSeconds;
        PROVISION_TIMEOUT_SECONDS = toString cfg.timeoutSeconds;
      };
      serviceConfig = {
        Type = "simple";
        ExecStart = "${cfg.package}/bin/dpptooth-provision";
        Restart = "on-failure";
        RestartSec = 10;
      };
    };
  };
}
