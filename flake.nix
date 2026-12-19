{
  description = "Wi-Fi Easy Connect (DPP) provisioning over BLE for headless Linux";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];

      forAllSystems = f:
        nixpkgs.lib.genAttrs systems (system: f system (import nixpkgs { inherit system; }));
    in
    {
      packages = forAllSystems (system: pkgs:
        let
          provision = import ./nix/package.nix {
            inherit pkgs;
            src = ./provision;
          };
        in
        {
          default = provision;
          dpptooth-provision = provision;
        } // nixpkgs.lib.optionalAttrs (system == "x86_64-linux") {
          android-apk =
            let
              androidPkgs = import nixpkgs {
                inherit system;
                config = {
                  allowUnfree = true;
                  android_sdk.accept_license = true;
                };
              };

              androidSdk = (androidPkgs.androidenv.composeAndroidPackages {
                platformVersions = [ "35" ];
                buildToolsVersions = [ "35.0.0" ];
                includeEmulator = false;
                includeSystemImages = false;
                includeNDK = false;
                includeCmake = false;
                includeSources = false;
                includeExtras = [ ];
              }).androidsdk;
            in
            androidPkgs.stdenvNoCC.mkDerivation {
              pname = "dpptooth-setup-apk";
              version = "1.0";
              src = ./android;

              nativeBuildInputs = with androidPkgs; [
                androidSdk
                jdk17
                zip
              ];

              ANDROID_HOME = "${androidSdk}/libexec/android-sdk";

              buildPhase = ''
                runHook preBuild

                export ANDROID_BUILD_TOOLS="$ANDROID_HOME/build-tools/35.0.0"
                export ANDROID_PLATFORM="$ANDROID_HOME/platforms/android-35"

                mkdir -p build/classes build/dex

                # aapt2 still requires a package attribute; AGP 8 derives it
                # from the namespace, so add it only for this direct build.
                sed 's#<manifest xmlns:android="http://schemas.android.com/apk/res/android">#<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="dev.dpptooth.provision">#' \
                  app/src/main/AndroidManifest.xml > build/AndroidManifest.xml

                "$ANDROID_BUILD_TOOLS/aapt2" link \
                  --manifest build/AndroidManifest.xml \
                  --version-code 1 \
                  --version-name 1.0 \
                  -I "$ANDROID_PLATFORM/android.jar" \
                  -o build/unaligned.apk

                javac --release 11 \
                  -classpath "$ANDROID_PLATFORM/android.jar" \
                  -d build/classes \
                  $(find app/src/main/java -name '*.java')

                jar --create --file build/classes.jar -C build/classes .

                "$ANDROID_BUILD_TOOLS/d8" --release \
                  --lib "$ANDROID_PLATFORM/android.jar" \
                  --min-api 29 \
                  --output build/dex \
                  build/classes.jar

                (cd build && zip -j unaligned.apk dex/classes.dex)
                "$ANDROID_BUILD_TOOLS/zipalign" -f -p 4 \
                  build/unaligned.apk build/aligned.apk

                keytool -genkeypair \
                  -keystore build/debug.keystore \
                  -storepass android \
                  -alias androiddebugkey \
                  -keypass android \
                  -dname "CN=Android Debug,O=Android,C=US" \
                  -keyalg RSA -keysize 2048 -validity 10000

                "$ANDROID_BUILD_TOOLS/apksigner" sign \
                  --ks build/debug.keystore \
                  --ks-key-alias androiddebugkey \
                  --ks-pass pass:android \
                  --key-pass pass:android \
                  --out build/dpptooth-setup.apk \
                  build/aligned.apk

                "$ANDROID_BUILD_TOOLS/apksigner" verify build/dpptooth-setup.apk

                runHook postBuild
              '';

              installPhase = ''
                runHook preInstall
                install -Dm644 build/dpptooth-setup.apk "$out/dpptooth-setup.apk"
                runHook postInstall
              '';
            };
        });

      nixosModules.default = import ./nix/module.nix;
      nixosModules.dpptooth = import ./nix/module.nix;
    };
}
