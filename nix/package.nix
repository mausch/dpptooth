{ pkgs, src }:

let
  pythonEnv = pkgs.python3.withPackages (ps: [ ps.bless ]);
in
pkgs.stdenvNoCC.mkDerivation {
  pname = "dpptooth-provision";
  version = "0.1.0";

  dontUnpack = true;
  nativeBuildInputs = [ pkgs.makeWrapper ];

  buildCommand = ''
    install -Dm644 ${src}/dpptooth-provision.py \
      $out/share/dpptooth-provision/dpptooth-provision.py
    makeWrapper ${pythonEnv}/bin/python3 $out/bin/dpptooth-provision \
      --add-flags $out/share/dpptooth-provision/dpptooth-provision.py
  '';
}
