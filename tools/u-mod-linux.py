#!/usr/bin/env python3
"""Linux .sb3umod Mod Manager for SB3Utage (S3HJ08).

Uses the upstream reference engine (tools/sb3umod/modpkg.py) + libbasara_disc.so to read only the
original files touched by active mods straight from your .rvz/.iso, stacks them over the active
translation patch (UserData/Riivolution/<id>/S3HJ08), writes a merged Riivolution layer under
UserData/Mods/.layer/<key>, and updates UserData/Config.toml overlay_roots (mod layer first).
"""
import argparse
import ctypes
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "sb3umod"))
import modpkg  # noqa: E402


class DiscImage:
    def __init__(self, lib_path: Path, disc_path: Path):
        self.lib = ctypes.CDLL(str(lib_path))
        self.lib.bd_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        self.lib.bd_open.restype = ctypes.c_void_p
        self.lib.bd_file_size.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lib.bd_file_size.restype = ctypes.c_int64
        self.lib.bd_read_file.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int,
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
        if not self.lib.bd_read_file(self.handle, enc, buf, sz, err, len(err)):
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


def state_path(data_dir: Path) -> Path:
    return data_dir / "Mods" / "mods.json"


def load_state(data_dir: Path) -> dict:
    p = state_path(data_dir)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"mods": []}


def save_state(data_dir: Path, state: dict):
    p = state_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def read_config_paths(config_path: Path):
    if not config_path.exists():
        return None, []
    text = config_path.read_text(encoding="utf-8")
    m_dvd = re.search(r'^\s*dvd_root\s*=\s*"([^"]+)"', text, re.M)
    dvd = Path(m_dvd.group(1)) if m_dvd else None
    m_ov = re.search(r'^\s*overlay_roots\s*=\s*\[(.*?)\]', text, re.M)
    roots = []
    if m_ov:
        roots = re.findall(r'"([^"]+)"', m_ov.group(1))
    return dvd, roots


def write_overlay_roots(config_path: Path, roots: list[str]):
    text = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    lines = text.splitlines()
    escaped = ", ".join('"' + r.replace("\\", "\\\\").replace('"', '\\"') + '"' for r in roots)
    val = f"[{escaped}]"

    sec_start = None
    sec_end = len(lines)
    for i, raw in enumerate(lines):
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"):
            if sec_start is not None:
                sec_end = i
                break
            if s[1:-1].strip() == "paths":
                sec_start = i

    if sec_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[paths]")
        lines.append(f"overlay_roots = {val}")
    else:
        pat = re.compile(r"^\s*overlay_roots\s*=")
        replaced = False
        for i in range(sec_start + 1, sec_end):
            if pat.match(lines[i]):
                lines[i] = f"overlay_roots = {val}"
                replaced = True
                break
        if not replaced:
            lines.insert(sec_end, f"overlay_roots = {val}")

    tmp = config_path.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(config_path)


def find_active_patch(data_dir: Path, overlay_roots: list[str]):
    riiv_base = (data_dir / "Riivolution").resolve()
    for r in overlay_roots:
        p = Path(r).resolve()
        if riiv_base in p.parents and (p / "patch.json").exists():
            meta = json.loads((p / "patch.json").read_text(encoding="utf-8"))
            label = f"{meta.get('id', p.name)}@{meta.get('version', '1.0')}"
            base_files = p / "S3HJ08"
            return p, (base_files if base_files.is_dir() else None), label
    return None, None, "jp"


def rebuild_layer(data_dir: Path, lib_path: Path, enable_mods: bool = True):
    cfg = data_dir / "Config.toml"
    dvd, roots = read_config_paths(cfg)
    mods_dir = (data_dir / "Mods").resolve()
    layer_base = mods_dir / ".layer"

    # Strip old mod layers from overlay_roots while preserving translation patch & user roots.
    non_mod_roots = [r for r in roots if layer_base not in Path(r).resolve().parents and Path(r).resolve() != layer_base]

    state = load_state(data_dir)
    active_entries = [m for m in state["mods"] if m.get("enabled", True)] if enable_mods else []

    if not active_entries:
        write_overlay_roots(cfg, non_mod_roots)
        print("[mods] No active mods; overlay_roots =", non_mod_roots)
        return

    if not dvd or not dvd.exists():
        raise RuntimeError("Original game RVZ/ISO (dvd_root) not found in Config.toml.")

    pkgs = []
    # List order in mods.json is top = highest priority; modpkg.merge expects lowest priority first.
    for entry in reversed(active_entries):
        pkg_file = mods_dir / entry["file"]
        if not pkg_file.exists():
            print(f"[mods] Warning: missing file {pkg_file}, skipping")
            continue
        pkgs.append(modpkg.Package.open(str(pkg_file)))

    if not pkgs:
        write_overlay_roots(cfg, non_mod_roots)
        return

    # Extract only the exact original files needed by these mods from the RVZ into .orig_cache.
    orig_cache = mods_dir / ".orig_cache"
    needed_paths = set()
    for pkg in pkgs:
        for f in pkg.manifest.get("files", []):
            if f.get("path"):
                needed_paths.add(f["path"])

    missing = [rel for rel in needed_paths if not (orig_cache / rel).exists()]
    if missing:
        with DiscImage(lib_path, dvd) as disc:
            for rel in sorted(missing):
                disc_rel = "files/" + rel.lstrip("/")
                data = disc.read_file(disc_rel)
                out = orig_cache / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)

    patch_root, base_files, base_label = find_active_patch(data_dir, non_mod_roots)
    res = modpkg.merge(
        str(orig_cache),
        pkgs,
        base_root=str(base_files) if base_files else None,
        base_label=base_label,
    )
    for p, why in res.refused:
        print(f"[mods] REFUSED {p.id or p.name}: {why}")
    for w in res.warnings:
        print(f"[mods] warning: {w}")

    if not res.applied:
        write_overlay_roots(cfg, non_mod_roots)
        print("[mods] No mods applied; overlay_roots unchanged.")
        return

    layer_dir = layer_base / res.key
    if layer_base.exists():
        for child in layer_base.iterdir():
            if child.resolve() != layer_dir.resolve():
                shutil.rmtree(child, ignore_errors=True)
    layer_dir.mkdir(parents=True, exist_ok=True)
    written = modpkg.write_layer(res, str(layer_dir), layout="riivolution")
    man = modpkg.member_manifest(res)
    man["base"] = base_label
    (layer_dir / "layer.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

    new_roots = [str(layer_dir)] + non_mod_roots
    write_overlay_roots(cfg, new_roots)
    print(f"[mods] Layer {res.key} built ({len(written)} files) for: "
          + ", ".join(f"{p.id}@{p.version}" for p in res.applied))


def main():
    ap = argparse.ArgumentParser(description="SB3Utage Linux .sb3umod Mod Manager")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "generated" / "linux-build" / "UserData")
    ap.add_argument("--lib", type=Path, default=ROOT / "generated" / "linux-build" / "libbasara_disc.so")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p_inst = sub.add_parser("install")
    p_inst.add_argument("file", type=Path)
    p_en = sub.add_parser("enable")
    p_en.add_argument("id")
    p_dis = sub.add_parser("disable")
    p_dis.add_argument("id")
    p_rm = sub.add_parser("remove")
    p_rm.add_argument("id")
    p_up = sub.add_parser("move-up")
    p_up.add_argument("id")
    p_dn = sub.add_parser("move-down")
    p_dn.add_argument("id")
    p_reb = sub.add_parser("rebuild")
    p_reb.add_argument("--no-mods", action="store_true")
    args = ap.parse_args()

    mods_dir = args.data_dir / "Mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    state = load_state(args.data_dir)

    if args.cmd == "list":
        if not state["mods"]:
            print("No .sb3umod mods installed. Install one with: sb3utage --install-mod <file.sb3umod>")
            return
        print("Installed .sb3umod mods (top = highest priority):")
        for idx, m in enumerate(state["mods"], 1):
            mark = "ON " if m.get("enabled", True) else "OFF"
            print(f"  {idx}. [{mark}] {m['id']} v{m.get('version', '?')} - {m.get('name', m['id'])} (by {m.get('author', '?')})")
        return

    if args.cmd == "install":
        src = args.file.resolve()
        if not src.exists():
            sys.exit(f"File not found: {src}")
        pkg = modpkg.Package.open(str(src))
        man = pkg.manifest
        mid = man["id"]
        dest_name = f"{mid}.sb3umod"
        shutil.copy2(src, mods_dir / dest_name)
        entry = {
            "id": mid,
            "name": man.get("name", mid),
            "version": man.get("version", ""),
            "author": man.get("author", ""),
            "description": man.get("description", ""),
            "file": dest_name,
            "sha256": pkg.sha256,
            "enabled": True,
        }
        state["mods"] = [m for m in state["mods"] if m["id"] != mid]
        state["mods"].insert(0, entry)
        save_state(args.data_dir, state)
        print(f"[mods] Installed {entry['name']} ({mid} v{entry['version']})")
        rebuild_layer(args.data_dir, args.lib, True)
        return

    if args.cmd in ("enable", "disable"):
        found = False
        for m in state["mods"]:
            if m["id"] == args.id:
                m["enabled"] = (args.cmd == "enable")
                found = True
        if not found:
            sys.exit(f"Mod not found: {args.id}")
        save_state(args.data_dir, state)
        rebuild_layer(args.data_dir, args.lib, True)
        return

    if args.cmd == "remove":
        kept = []
        removed = None
        for m in state["mods"]:
            if m["id"] == args.id:
                removed = m
            else:
                kept.append(m)
        if not removed:
            sys.exit(f"Mod not found: {args.id}")
        (mods_dir / removed["file"]).unlink(missing_ok=True)
        state["mods"] = kept
        save_state(args.data_dir, state)
        print(f"[mods] Removed {args.id}")
        rebuild_layer(args.data_dir, args.lib, True)
        return

    if args.cmd in ("move-up", "move-down"):
        mods = state["mods"]
        idx = next((i for i, m in enumerate(mods) if m["id"] == args.id), -1)
        if idx < 0:
            sys.exit(f"Mod not found: {args.id}")
        if args.cmd == "move-up" and idx > 0:
            mods[idx - 1], mods[idx] = mods[idx], mods[idx - 1]
        elif args.cmd == "move-down" and idx < len(mods) - 1:
            mods[idx + 1], mods[idx] = mods[idx], mods[idx + 1]
        save_state(args.data_dir, state)
        rebuild_layer(args.data_dir, args.lib, True)
        return

    if args.cmd == "rebuild":
        rebuild_layer(args.data_dir, args.lib, enable_mods=not args.no_mods)


if __name__ == "__main__":
    main()
