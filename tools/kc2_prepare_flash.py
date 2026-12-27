#!/usr/bin/env python3
"""Prepare RockUSB chunk files from a new Armbian .img without replacing the bootloader.

KC2's GitHub Actions U-Boot IDB is not accepted by this board's BootROM. The
known-good first 16 MiB (raw_00 prefix) must stay on eMMC; only MBR sector 0
gets the new rootfs size, and sectors 32768.. get the new rootfs.

Usage:
  tools/kc2_prepare_flash.py --image /tmp/kc2-new.img \
      --good-boot /flash-staging/raw_00 --out /workspace/kc2-images/flash
"""

import argparse
import hashlib
import json
import os
import struct

CHUNK_SECTORS = 524288  # 256 MiB
BOOT_SECTORS = 32768    # 16 MiB, contains MBR + IDB/TPL/SPL/ATF


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="decompressed Armbian .img")
    ap.add_argument("--good-boot", required=True, help="known-good raw_00 chunk")
    ap.add_argument("--out", required=True, help="output directory for chunks")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    total_sectors = os.path.getsize(args.image) // 512
    with open(args.image, "rb") as f:
        mbr = f.read(512)
        if mbr[510:512] != b"\x55\xaa":
            raise SystemExit("invalid MBR signature")
        root_start, root_sectors = struct.unpack_from("<II", mbr, 446 + 8)
        if root_start != BOOT_SECTORS:
            raise SystemExit(f"unexpected root start {root_start}, want {BOOT_SECTORS}")

    with open(args.good_boot, "rb") as f:
        good_mbr = f.read(512)
        if good_mbr[510:512] != b"\x55\xaa":
            raise SystemExit("invalid known-good MBR signature")
        good_boot = good_mbr + f.read(BOOT_SECTORS * 512 - 512)

    # Keep known-good bootcode (bytes 0..445), take only the new partition entry.
    safe_mbr = good_mbr[:446] + mbr[446:510] + b"\x55\xaa"

    boot_path = os.path.join(args.out, "safe_boot16.bin")
    with open(boot_path, "wb") as f:
        f.write(safe_mbr)
        f.write(good_boot[512:])

    manifest = {
        "image": args.image,
        "total_sectors": total_sectors,
        "root_start": root_start,
        "root_sectors": root_sectors,
        "root_uuid": None,
        "chunks": [
            {"file": "safe_boot16.bin", "begin_sector": 0,
             "size_sectors": BOOT_SECTORS, "sha256": sha256(boot_path)}
        ],
    }

    with open(args.image, "rb") as f:
        f.seek(root_start * 512 + 1024)
        sb = f.read(120)
        if struct.unpack_from("<H", sb, 56)[0] == 0xEF53:
            uid = sb[104:120]
            manifest["root_uuid"] = ":".join(uid[i:i + 4].hex() for i in range(0, 16, 4))

        f.seek(root_start * 512)
        remaining = root_sectors
        idx = 0
        while remaining > 0:
            n = min(CHUNK_SECTORS, remaining)
            name = f"root_{idx:02d}"
            path = os.path.join(args.out, name)
            left = n * 512
            with open(path, "wb") as out:
                while left > 0:
                    b = f.read(min(left, 4 * 1024 * 1024))
                    if not b:
                        raise SystemExit("short read on image")
                    out.write(b)
                    left -= len(b)
            manifest["chunks"].append({
                "file": name,
                "begin_sector": root_start + idx * CHUNK_SECTORS,
                "size_sectors": n,
                "sha256": sha256(path),
            })
            remaining -= n
            idx += 1

    with open(os.path.join(args.out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print(json.dumps({k: v for k, v in manifest.items() if k != "chunks"}, indent=2))
    print(f"chunks: {len(manifest['chunks'])}")


if __name__ == "__main__":
    main()
