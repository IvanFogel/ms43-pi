#!/bin/bash
# Keep this development-only signing identity out of both source and distribution.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
state="${XDG_STATE_HOME:-$HOME/.local/state}/ms43-pi/signing"
test ! -L "$state"
mkdir -p -m 700 "$state" out
if [[ ! -O "$state" || $(stat -c %a "$state") != 700 ]]; then
    echo "Expected a private signing directory owned by this user" >&2
    exit 1
fi
ks="$state/dev.p12"
pw="$state/dev.pass"
if [[ ! -e "$ks" ]]; then
    if [[ ! -e "$pw" ]]; then
        python3 -c 'from pathlib import Path; import sys,secrets; Path(sys.argv[1]).open("x").write(secrets.token_hex(32) + "\n")' "$pw"
    fi
    keytool -genkeypair -alias ms43pi-dev -keyalg RSA -keysize 3072 -validity 3650 -storetype PKCS12 \
        -keystore "$ks" -storepass:file "$pw" -keypass:file "$pw" -dname "CN=MS43 Pi Development" -noprompt
fi
unsigned=android/app/build/outputs/apk/release/app-release-unsigned.apk
build=$(mktemp -d out/.sign.XXXXXX)
trap 'rm -rf -- "$build"' EXIT
zipalign -P 16 -f 4 "$unsigned" "$build/aligned.apk"
apksigner sign --ks "$ks" --ks-key-alias ms43pi-dev --ks-pass "file:$pw" \
    --out "$build/app.apk" "$build/aligned.apk"
apksigner verify --verbose --print-certs "$build/app.apk"
zipalign -P 16 -c 4 "$build/app.apk"
aapt dump permissions "$build/app.apk" >"$build/permissions"
if grep -qw 'android.permission.INTERNET' "$build/permissions"; then
    echo "Unexpected network permission" >&2
    exit 1
fi
mv "$build/app.apk" out/MS43-Pi.apk
