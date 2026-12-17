#!/usr/bin/env python3
"""Linux Indonesian translation patch installer & switcher for SB3Utage (S3HJ08).

Reads patches.json, downloads the selected SB3UPAT1 .patch (or uses a local .patch file),
reads original files straight from your .rvz/.iso via libbasara_disc.so, decodes VCDIFF
patches with tools/sb3umod/vcdiff.py, verifies every file's SHA-1, writes the Riivolution
overlay under UserData/Riivolution/<id>, and updates UserData/Config.toml.
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import struct
import sys
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "sb3umod"))
import vcdiff  # noqa: E402


def load_catalog():
    data = json.loads((ROOT / "patches.json").read_text(encoding="utf-8"))
    items = {}
    for entry in data.get("patches", []) + data.get("patches2", []):
        items[entry["id"]] = entry
    return items


class DiscImage:
    def __init__(self, lib_path: Path, disc_path: Path):
        self.lib = ctypes.CDLL(str(lib_path))
        self.lib.bd_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        self.lib.bd_open.restype = ctypes.c_void_p
        self.lib.bd_file_size.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lib.bd_file_size.restype = ctypes.c_int64
        self.lib.bd_read_file.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.c_int64,
            ctypes.c_char_p,
            ctypes.c_int,
        ]
        self.lib.bd_read_file.restype = ctypes.c_int
        self.lib.bd_close.argtypes = [ctypes.c_void_p]
        self.lib.bd_close.restype = None

        err = ctypes.create_string_buffer(512)
        self.handle = self.lib.bd_open(str(disc_path).encode("utf-8"), err, len(err))
        if not self.handle:
            raise RuntimeError(f"Failed to open disc {disc_path}: {err.value.decode('utf-8', 'replace')}")

    def read_file(self, disc_rel: str) -> bytes:
        enc = disc_rel.encode("utf-8")
        sz = self.lib.bd_file_size(self.handle, enc)
        if sz < 0:
            raise FileNotFoundError(f"Not on disc: {disc_rel}")
        buf = (ctypes.c_ubyte * sz)()
        err = ctypes.create_string_buffer(512)
        ok = self.lib.bd_read_file(self.handle, enc, buf, sz, err, len(err))
        if not ok:
            raise RuntimeError(f"Read failed for {disc_rel}: {err.value.decode('utf-8', 'replace')}")
        return bytes(buf)

    def close(self):
        if getattr(self, "handle", None):
            self.lib.bd_close(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def download_file(url: str, dest: Path, expected_sha256: str | None = None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and expected_sha256:
        h = hashlib.sha256(dest.read_bytes()).hexdigest().lower()
        if h == expected_sha256.lower():
            print(f"[patch] Using cached {dest.name} (SHA-256 OK)")
            return
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"[patch] Downloading {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "SB3Utage-Linux/1.0"})
    with urllib.request.urlopen(req) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length", "0") or "0")
        done = 0
        sha = hashlib.sha256()
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            sha.update(chunk)
            done += len(chunk)
            if total > 0:
                pct = done * 100.0 / total
                print(f"\r[patch]   {done / 1e6:.1f} / {total / 1e6:.1f} MB ({pct:.1f}%)", end="", flush=True)
        print()
    digest = sha.hexdigest().lower()
    if expected_sha256 and digest != expected_sha256.lower():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"SHA-256 mismatch: got {digest}, expected {expected_sha256}")
    tmp.replace(dest)
    print(f"[patch] Saved {dest} (SHA-256 verified)")


def update_config_toml(config_path: Path, overlay_root: Path | None, enable_textures: bool):
    text = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    lines = text.splitlines()

    def set_key(section: str, key: str, value_literal: str):
        nonlocal lines
        sec_start = None
        sec_end = len(lines)
        for i, raw in enumerate(lines):
            s = raw.strip()
            if s.startswith("[") and s.endswith("]"):
                name = s[1:-1].strip()
                if sec_start is not None:
                    sec_end = i
                    break
                if name == section:
                    sec_start = i
        if sec_start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(f"[{section}]")
            lines.append(f"{key} = {value_literal}")
            return
        pat = re.compile(rf"^\s*{re.escape(key)}\s*=")
        for i in range(sec_start + 1, sec_end):
            if pat.match(lines[i]):
                lines[i] = f"{key} = {value_literal}"
                return
        lines.insert(sec_end, f"{key} = {value_literal}")

    if overlay_root is None:
        set_key("paths", "overlay_roots", "[]")
    else:
        esc = str(overlay_root).replace("\\", "\\\\").replace('"', '\\"')
        set_key("paths", "overlay_roots", f'["{esc}"]')
    set_key("video", "texture_replacements", "true" if enable_textures else "false")

    tmp = config_path.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(config_path)


def install_patch(patch_file: Path, disc_path: Path, data_dir: Path, lib_path: Path):
    with open(patch_file, "rb") as f:
        if f.read(8) != b"SB3UPAT1":
            raise RuntimeError("Not a valid SB3UPAT1 patch file.")
        hdr_len = struct.unpack(">I", f.read(4))[0]
        header = json.loads(f.read(hdr_len).decode("utf-8"))
        pid = header["id"]
        print(f"[patch] Installing {header.get('name', pid)} v{header.get('version', '')} ({header['files']} files)...")

        riiv_dir = data_dir / "Riivolution" / pid
        riiv_dir.mkdir(parents=True, exist_ok=True)
        tex_dir = data_dir / "texture_replacements"
        has_textures = False

        with DiscImage(lib_path, disc_path) as disc:
            total_files = header["files"]
            for idx in range(1, total_files + 1):
                out_rel = f.read(struct.unpack(">H", f.read(2))[0]).decode("utf-8").replace("\\", "/")
                disc_rel = f.read(struct.unpack(">H", f.read(2))[0]).decode("utf-8").replace("\\", "/")
                kind, ssize = struct.unpack(">BI", f.read(5))
                ssha = f.read(20)
                dsize = struct.unpack(">I", f.read(4))[0]
                dsha = f.read(20)
                plen = struct.unpack(">I", f.read(4))[0]
                payload = zlib.decompress(f.read(plen))

                if out_rel.startswith("Textures/"):
                    has_textures = True
                    dest = tex_dir / out_rel[len("Textures/"):]
                else:
                    dest = riiv_dir / out_rel

                if dest.exists() and dest.stat().st_size == dsize:
                    if hashlib.sha1(dest.read_bytes()).digest() == dsha:
                        continue

                if kind == 0:
                    src = disc.read_file(disc_rel)
                    if len(src) != ssize or hashlib.sha1(src).digest() != ssha:
                        raise RuntimeError(f"Source SHA-1 mismatch for {disc_rel}")
                    result = bytes(vcdiff.decode(src, payload, dsize))
                else:
                    result = payload

                if len(result) != dsize or hashlib.sha1(result).digest() != dsha:
                    raise RuntimeError(f"Output SHA-1 mismatch for {out_rel}")

                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(result)
                if idx % 25 == 0 or idx == total_files:
                    print(f"\r[patch]   Applied {idx}/{total_files} files...", end="", flush=True)
            print()

        if f.read(8) != b"SB3UEND1" or struct.unpack(">I", f.read(4))[0] != header["files"]:
            raise RuntimeError("Corrupt patch trailer.")

        xml = header.get("xml")
        xml_name = header.get("xml_name") or "S3HJ08.xml"
        if xml:
            xml_path = riiv_dir / "riivolution" / xml_name
            xml_path.parent.mkdir(parents=True, exist_ok=True)
            xml_path.write_text(xml, encoding="utf-8")

        (riiv_dir / "patch.json").write_text(json.dumps(header, indent=2), encoding="utf-8")
        update_config_toml(data_dir / "Config.toml", riiv_dir, has_textures)
        print(f"[patch] Done! Enabled overlay: {riiv_dir} (textures={has_textures})")


def main():
    ap = argparse.ArgumentParser(description="SB3Utage Linux Indonesian translation patch manager")
    ap.add_argument("--list", action="store_true", help="List available patches from patches.json")
    ap.add_argument("--install", metavar="ID_OR_FILE", help="Patch ID (full, full-sn, desc) or path to .patch file")
    ap.add_argument("--disable", action="store_true", help="Disable Indonesian patch (revert to Japanese)")
    ap.add_argument("--disc", type=Path, help="Path to S3HJ08 .rvz or .iso (default: read from Config.toml)")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "generated" / "linux-build" / "UserData")
    ap.add_argument("--lib", type=Path, default=ROOT / "generated" / "linux-build" / "libbasara_disc.so")
    args = ap.parse_args()

    catalog = load_catalog()
    if args.list or (not args.install and not args.disable):
        print("Available Indonesian patches (patches.json):")
        for pid, item in catalog.items():
            print(f"  - {pid:8s} v{item['version']:6s} ({item['size'] / 1e6:5.1f} MB)  {item['url']}")
        print("\nUsage:")
        print("  u-patch-linux.py --install desc|full|full-sn")
        print("  u-patch-linux.py --disable")
        return

    if args.disable:
        update_config_toml(args.data_dir / "Config.toml", None, False)
        print("[patch] Disabled overlay patch (reverted to original Japanese).")
        return

    disc_path = args.disc
    if disc_path is None:
        cfg = args.data_dir / "Config.toml"
        if cfg.exists():
            m = re.search(r'^\s*dvd_root\s*=\s*"([^"]+)"', cfg.read_text(encoding="utf-8"), re.M)
            if m:
                disc_path = Path(m.group(1))
    if not disc_path or not disc_path.exists():
        sys.exit(f"Disc image not found. Pass --disc /path/to/game.rvz")

    if args.install in catalog:
        entry = catalog[args.install]
        patch_file = args.data_dir / "Patch" / Path(entry["url"]).name
        download_file(entry["url"], patch_file, entry.get("sha256"))
    else:
        patch_file = Path(args.install)
        if not patch_file.exists():
            sys.exit(f"Patch not found: {args.install}")

    install_patch(patch_file, disc_path, args.data_dir, args.lib)


if __name__ == "__main__":
    main()
