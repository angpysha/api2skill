#!/usr/bin/env bash
# Native AOT publish for Linux, run inside ubuntu:22.04 so the binary links against an
# older glibc (it ends up needing GLIBC_2.34: Ubuntu 22.04+, Debian 12+, RHEL 9+).
#
#   docker run --rm -v "$PWD:/src" -w /src ubuntu:22.04 \
#     bash scripts/ci/linux-aot-publish.sh linux-x64 out/linux-x64 0.8.0
#
# InvariantGlobalization: Linux AOT otherwise aborts at start-up when libicu is missing
# (slim containers, minimal servers). The tool does not need culture-specific data.
set -euo pipefail

rid="$1"
out="$2"
version="$3"

export DEBIAN_FRONTEND=noninteractive DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
apt-get update -qq
apt-get install -y -qq clang zlib1g-dev curl ca-certificates libicu70 >/dev/null
curl -sSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 10.0 --install-dir /opt/dotnet >/dev/null
export PATH="/opt/dotnet:$PATH"

dotnet publish src/Api2Skill/Api2Skill.csproj \
  --configuration Release \
  -r "$rid" \
  -p:PublishAot=true \
  -p:InvariantGlobalization=true \
  -p:DebugType=none \
  -p:DebugSymbols=false \
  -p:Version="$version" \
  -o "$out"

# The container runs as root; hand the output back to the runner user.
chown -R "${HOST_UID:-0}:${HOST_GID:-0}" "$out" src/Api2Skill/bin src/Api2Skill/obj
