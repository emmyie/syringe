#!/bin/sh
# Repeat setup and check.sh from nothing in a clean Debian container.
# The downloaded archives are passed in read-only, so this also tests building without the original servers.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
copy=$(mktemp -d)
trap 'rm -rf "$copy"' EXIT
git -C "$root" ls-files --cached --others --exclude-standard -z | tar -C "$root" --null -T - -cf - | tar -C "$copy" -xf -
podman run --rm -v "$copy:/src:rw,Z" -v "$root/.tools/dl:/mirror:ro" -e SYRINGE_MIRROR=/mirror -w /src docker.io/library/debian:trixie sh -euc '
    apt-get update -qq && apt-get install -y -qq --no-install-recommends clang-19 python3 libc6-dev >/dev/null 2>&1
    python3 tools/setup.py
    . .tools/env.sh
    spikes/s1-toolchain/check.sh
'
