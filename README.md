# compress-quine-relay
An uroboros archive with 5 archive format

```text
relay.zip → relay.rar.gz → relay.rar → relay.7z → relay.tar.zst → relay.zip
```
## generate
```sh
python3 five.py
```
## verify
install `unzip`, `gzip`, `unrar`, `7z`, `zstd`, `tar`, `cmp` and run:
```sh
sh verify-five.sh
```
