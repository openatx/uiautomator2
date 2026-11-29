#!/bin/bash
#
# Ensure uiautomator2/assets/u2.apk exists before packaging.
#
# The device side server now lives in server/ (see server/README.md). Build it
# locally with `make server-apk`, or let this script fetch the apk that the
# release workflow published as the `u2-<VERSION>` release. An already present
# apk is kept: a local build must never be replaced by a download.

set -e

cd "$(dirname $0)"

# server/VERSION is the single source of truth for the device side version.
U2_VERSION=$(cat ../../server/VERSION)

function download() {
    local URL=$1
    local OUTPUT=$2
    echo ">> download $URL -> $OUTPUT"
    curl -fL "$URL" --output "$OUTPUT"
}

function download_apk() {
    local URL="https://github.com/openatx/uiautomator2/releases/download/u2-$U2_VERSION/u2.apk"
    if ! download "$URL" "u2.apk"; then
        echo "!! cannot download u2.apk $U2_VERSION" >&2
        echo "!! either run 'make server-apk' (needs JDK 17 + Android SDK) or wait for the next release" >&2
        exit 1
    fi
    unzip -tq "u2.apk"
}

echo "U2_VERSION: $U2_VERSION"

if [ -f u2.apk ]; then
    echo ">> u2.apk already in assets, skip download (remove it to fetch a fresh copy)"
    exit 0
fi

download_apk
cat > version.json <<EOF
{
  "u2.apk": "$U2_VERSION"
}
EOF
