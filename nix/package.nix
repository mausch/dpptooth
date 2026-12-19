{ pkgs, src }:

let
  pythonEnv = pkgs.python3.withPackages (ps: [ ps.bless ]);
in
pkgs.stdenvNoCC.mkDerivation {
  pname = "dpptooth-provision";
  version = "0.1.0";

  dontUnpack = true;

  buildCommand = ''
    install -Dm755 ${src}/dpptooth-provision.py $out/bin/dpptooth-provision
    substituteInPlace $out/bin/dpptooth-provision \
      --replace-quiet '#!/usr/bin/env python3' '#!${pythonEnv}/bin/python3'
  '';
}
