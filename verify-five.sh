#!/bin/sh
# Usage: sh verify-five.sh [starting.zip]. Only decode one complete circuit.
set -eu
src=${1:-"$(dirname "$0")/relay.zip"}
dir=$(mktemp -d)
printf 'Intermediate stages: %s\n' "$dir"
unzip -t "$src"
unzip -p "$src" relay.rar.gz > "$dir/relay.rar.gz"
gzip -d "$dir/relay.rar.gz"
unrar p -inul "$dir/relay.rar" relay.7z > "$dir/relay.7z"
7z x -so "$dir/relay.7z" relay.tar.zst > "$dir/relay.tar.zst"
zstd -dq "$dir/relay.tar.zst" -o "$dir/relay.tar"
tar -xOf "$dir/relay.tar" relay.zip > "$dir/relay-last.zip"
cmp "$src" "$dir/relay-last.zip"
echo 'Round trip: byte-identical.'
