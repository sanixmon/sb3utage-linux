#!/usr/bin/env python3
"""SB3Utage Linux GTK4 Desktop Launcher (replaces Windows-only WinForms pc-launcher)."""
import ctypes
import datetime
import json
import os
import re
import subprocess
import sys
import threading
import webbrowser
import zipfile
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BD = ROOT / "generated" / "linux-build"
EXE = BD / "WiiCompiled"
DATA_DIR = Path(os.environ.get("SB3UTAGE_DATA_DIR", str(BD / "UserData")))
CONFIG_PATH = DATA_DIR / "Config.toml"
LIB_PATH = BD / "libbasara_disc.so"
PATCH_SCRIPT = ROOT / "tools" / "u-patch-linux.py"
MOD_SCRIPT = ROOT / "tools" / "u-mod-linux.py"
MODSTUDIO_SERVE = ROOT / "tools" / "modstudio" / "serve.mjs"


def read_toml_value(section: str, key: str, default: str = "") -> str:
    if not CONFIG_PATH.exists():
        return default
    in_sec = False
    pat = re.compile(rf"^\s*{re.escape(key)}\s*=\s*(.+?)\s*$")
    for raw in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"):
            in_sec = s[1:-1].strip() == section
            continue
        if in_sec:
            m = pat.match(raw)
            if m:
                return m.group(1).strip().strip('"')
    return default


def write_toml_value(section: str, key: str, literal: str):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lines = CONFIG_PATH.read_text(encoding="utf-8").splitlines() if CONFIG_PATH.exists() else []
    sec_start = None
    sec_end = len(lines)
    for i, raw in enumerate(lines):
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"):
            if sec_start is not None:
                sec_end = i
                break
            if s[1:-1].strip() == section:
                sec_start = i
    if sec_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"[{section}]")
        lines.append(f"{key} = {literal}")
    else:
        pat = re.compile(rf"^\s*{re.escape(key)}\s*=")
        for i in range(sec_start + 1, sec_end):
            if pat.match(lines[i]):
                lines[i] = f"{key} = {literal}"
                break
        else:
            lines.insert(sec_end, f"{key} = {literal}")
    tmp = CONFIG_PATH.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(CONFIG_PATH)


def validate_disc_header(path: Path) -> tuple[bool, str]:
    if not LIB_PATH.exists():
        return True, "S3HJ08"
    lib = ctypes.CDLL(str(LIB_PATH))
    lib.bd_read_header.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.bd_read_header.restype = ctypes.c_int
    hdr = (ctypes.c_ubyte * 8)()
    err = ctypes.create_string_buffer(256)
    ok = lib.bd_read_header(str(path).encode("utf-8"), hdr, err, len(err))
    if not ok:
        return False, err.value.decode("utf-8", "replace")
    gid = bytes(hdr[:6]).decode("ascii", "replace")
    if gid != "S3HJ08":
        return False, f"File ini adalah {gid}, bukan Sengoku Basara 3 Utage (S3HJ08)."
    return True, gid


class LauncherWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="SB3Utage Linux Launcher")
        self.set_default_size(760, 580)
        self.modstudio_proc = None

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root_box.set_margin_top(12)
        root_box.set_margin_bottom(12)
        root_box.set_margin_start(14)
        root_box.set_margin_end(14)
        self.set_child(root_box)

        # Header
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        icon_file = ROOT / "pc-launcher" / "src" / "Launcher" / "icon.png"
        if icon_file.exists():
            pic = Gtk.Image.new_from_file(str(icon_file))
            pic.set_pixel_size(56)
            header.append(pic)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lbl_title = Gtk.Label(xalign=0)
        lbl_title.set_markup("<span size='x-large' weight='bold'>Sengoku Basara 3 Utage — Linux x86_64</span>")
        lbl_sub = Gtk.Label(xalign=0, label="Native Static Recompilation (WiiCompiled + Dawn Vulkan + SDL3)")
        lbl_sub.add_css_class("dim-label")
        title_box.append(lbl_title)
        title_box.append(lbl_sub)
        header.append(title_box)
        root_box.append(header)

        # Notebook tabs
        self.nb = Gtk.Notebook()
        self.nb.set_vexpand(True)
        root_box.append(self.nb)

        self._build_home_tab()
        self._build_patch_tab()
        self._build_mods_tab()
        self._build_settings_tab()

        # Status log output at bottom
        self.log_buf = Gtk.TextBuffer()
        log_view = Gtk.TextView(buffer=self.log_buf, editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        log_scroll = Gtk.ScrolledWindow(min_content_height=105, max_content_height=130)
        log_scroll.set_child(log_view)
        root_box.append(log_scroll)

        self.refresh_all()

    def log(self, msg: str):
        def _append():
            end = self.log_buf.get_end_iter()
            self.log_buf.insert(end, msg.rstrip() + "\n")
            return False
        GLib.idle_add(_append)

    def run_cmd_async(self, cmd: list[str], on_done=None):
        def _worker():
            self.log("$ " + " ".join(cmd))
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in proc.stdout:
                    self.log(line)
                rc = proc.wait()
                self.log(f"[selesai, exit={rc}]")
            except Exception as exc:
                self.log(f"[error] {exc}")
            if on_done:
                GLib.idle_add(lambda: (on_done(), False)[1])
        threading.Thread(target=_worker, daemon=True).start()

    # --- Tab 1: Beranda ---
    def _build_home_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(14); box.set_margin_bottom(14); box.set_margin_start(14); box.set_margin_end(14)

        self.lbl_disc = Gtk.Label(xalign=0, wrap=True)
        self.lbl_patch = Gtk.Label(xalign=0, wrap=True)
        self.lbl_mods = Gtk.Label(xalign=0, wrap=True)
        for lbl in (self.lbl_disc, self.lbl_patch, self.lbl_mods):
            box.append(lbl)

        btn_disc = Gtk.Button(label="Pilih File Game (.rvz / .iso)...")
        btn_disc.connect("clicked", self._on_pick_disc)
        box.append(btn_disc)

        box.append(Gtk.Separator())

        play_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_play = Gtk.Button(label="Mainkan SB3Utage")
        btn_play.add_css_class("suggested-action")
        btn_play.set_hexpand(True)
        btn_play.connect("clicked", lambda *_: self._launch_game(no_mods=False))
        play_row.append(btn_play)

        btn_nomod = Gtk.Button(label="Main Tanpa Mod")
        btn_nomod.connect("clicked", lambda *_: self._launch_game(no_mods=True))
        play_row.append(btn_nomod)
        box.append(play_row)

        btn_ms = Gtk.Button(label="Buka SB3U Mod Studio (Browser Lokal)")
        btn_ms.connect("clicked", self._on_open_modstudio)
        box.append(btn_ms)

        tips = Gtk.Label(
            xalign=0,
            wrap=True,
            label="Hotkey di dalam game:\n"
                  "• F10: Menu Pengaturan (Save State 5 slot, Cheats, Gecko, Kamera Atas, Warna/FXAA, Gamepad)\n"
                  "• F5 / F9: Quick Save / Quick Load  |  F6: Lock-On  |  F7 / F8: Jarak Kamera  |  F11: Fullscreen",
        )
        tips.add_css_class("dim-label")
        box.append(tips)

        self.nb.append_page(box, Gtk.Label(label="Beranda"))

    def _on_pick_disc(self, *_):
        dialog = Gtk.FileDialog(title="Pilih File Sengoku Basara 3 Utage (.rvz / .iso)")
        def _cb(dlg, res):
            try:
                f = dlg.open_finish(res)
            except Exception:
                return
            if not f:
                return
            p = Path(f.get_path())
            ok, info = validate_disc_header(p)
            if not ok:
                self.log(f"[disc] Ditolak: {info}")
                return
            esc = str(p).replace("\\", "\\\\").replace('"', '\\"')
            write_toml_value("paths", "dvd_root", f'"{esc}"')
            self.log(f"[disc] File game disetel ke {p} ({info})")
            self.refresh_all()
        dialog.open(self, None, _cb)

    def _launch_game(self, no_mods: bool = False):
        if not EXE.exists():
            self.log(f"[play] Binary tidak ditemukan: {EXE}")
            return
        if no_mods:
            subprocess.run([sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "rebuild", "--no-mods"])
        env = os.environ.copy()
        env["SB3UTAGE_DATA_DIR"] = str(DATA_DIR)
        self.log(f"[play] Menjalankan {EXE}" + (" (tanpa mod)" if no_mods else "") + "...")
        subprocess.Popen([str(EXE)], cwd=str(BD), env=env)

    def _on_open_modstudio(self, *_):
        if self.modstudio_proc is None or self.modstudio_proc.poll() is not None:
            self.modstudio_proc = subprocess.Popen(["node", str(MODSTUDIO_SERVE), "8765"], cwd=str(ROOT))
            self.log("[modstudio] Server lokal dijalankan di http://localhost:8765/modstudio/")
        webbrowser.open("http://localhost:8765/modstudio/")

    # --- Tab 2: Patch Terjemahan ---
    def _build_patch_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(14); box.set_margin_bottom(14); box.set_margin_start(14); box.set_margin_end(14)

        info = Gtk.Label(
            xalign=0,
            wrap=True,
            label="Pilih patch terjemahan Bahasa Indonesia (diunduh resmi dari patches.json dan diverifikasi SHA-256/SHA-1):",
        )
        box.append(info)

        patches = [
            ("full-sn", "Full Patch Indo + Tekstur Sin-Nohara v1.4.0 (~322 MB) — Teks + Tekstur UI Indo"),
            ("full", "Full Patch Indo v1.4.0 (~265 MB) — Terjemahan Teks Penuh"),
            ("desc", "Deskripsi Only v1.0 (~0,2 MB) — Ringan, Deskripsi Item/Skill"),
        ]
        for pid, desc in patches:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            lbl = Gtk.Label(xalign=0, label=desc, hexpand=True, wrap=True)
            btn = Gtk.Button(label="Pasang / Aktifkan")
            btn.connect("clicked", lambda _b, p=pid: self.run_cmd_async(
                [sys.executable, str(PATCH_SCRIPT), "--install", p, "--data-dir", str(DATA_DIR)],
                on_done=self.refresh_all,
            ))
            row.append(lbl)
            row.append(btn)
            box.append(row)

        btn_jp = Gtk.Button(label="Nonaktifkan Patch (Kembali ke Jepang Asli)")
        btn_jp.connect("clicked", lambda *_: self.run_cmd_async(
            [sys.executable, str(PATCH_SCRIPT), "--disable", "--data-dir", str(DATA_DIR)],
            on_done=self.refresh_all,
        ))
        box.append(btn_jp)

        self.nb.append_page(box, Gtk.Label(label="Patch Indo"))

    # --- Tab 3: Mods (.sb3umod) ---
    def _build_mods_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(14); box.set_margin_bottom(14); box.set_margin_start(14); box.set_margin_end(14)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_add = Gtk.Button(label="Tambah Mod (.sb3umod)...")
        btn_add.add_css_class("suggested-action")
        btn_add.connect("clicked", self._on_add_mod)
        btn_rebuild = Gtk.Button(label="Bangun Ulang Layer Mod")
        btn_rebuild.connect("clicked", lambda *_: self.run_cmd_async(
            [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "rebuild"],
            on_done=self.refresh_all,
        ))
        top.append(btn_add)
        top.append(btn_rebuild)
        box.append(top)

        self.mods_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sc = Gtk.ScrolledWindow(vexpand=True)
        sc.set_child(self.mods_list)
        box.append(sc)

        self.nb.append_page(box, Gtk.Label(label="Mods (.sb3umod)"))

    def _on_add_mod(self, *_):
        dialog = Gtk.FileDialog(title="Pilih File Mod (.sb3umod)")
        def _cb(dlg, res):
            try:
                f = dlg.open_finish(res)
            except Exception:
                return
            if f:
                self.run_cmd_async(
                    [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "install", f.get_path()],
                    on_done=self.refresh_all,
                )
        dialog.open(self, None, _cb)

    def _refresh_mods_list(self):
        while (child := self.mods_list.get_first_child()) is not None:
            self.mods_list.remove(child)
        mp = DATA_DIR / "Mods" / "mods.json"
        mods = json.loads(mp.read_text(encoding="utf-8")).get("mods", []) if mp.exists() else []
        if not mods:
            lbl = Gtk.Label(xalign=0, label="Belum ada mod .sb3umod terpasang.")
            lbl.add_css_class("dim-label")
            self.mods_list.append(lbl)
            return
        for m in mods:
            mid = m["id"]
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            chk = Gtk.CheckButton(active=m.get("enabled", True))
            chk.connect("toggled", lambda c, i=mid: self.run_cmd_async(
                [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "enable" if c.get_active() else "disable", i],
                on_done=self.refresh_all,
            ))
            lbl = Gtk.Label(xalign=0, hexpand=True, label=f"{m.get('name', mid)} v{m.get('version', '')} — {m.get('author', '')}")
            btn_up = Gtk.Button(label="↑")
            btn_up.connect("clicked", lambda _b, i=mid: self.run_cmd_async(
                [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "move-up", i],
                on_done=self.refresh_all,
            ))
            btn_dn = Gtk.Button(label="↓")
            btn_dn.connect("clicked", lambda _b, i=mid: self.run_cmd_async(
                [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "move-down", i],
                on_done=self.refresh_all,
            ))
            btn_rm = Gtk.Button(label="Hapus")
            btn_rm.connect("clicked", lambda _b, i=mid: self.run_cmd_async(
                [sys.executable, str(MOD_SCRIPT), "--data-dir", str(DATA_DIR), "remove", i],
                on_done=self.refresh_all,
            ))
            for w in (chk, lbl, btn_up, btn_dn, btn_rm):
                row.append(w)
            self.mods_list.append(row)

    # --- Tab 4: Pengaturan & Save ---
    def _build_settings_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(14); box.set_margin_bottom(14); box.set_margin_start(14); box.set_margin_end(14)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.res_opts = ["0.5", "0.75", "1.0", "1.5", "2.0", "3.0", "4.0"]
        self.dd_res = Gtk.DropDown.new_from_strings([f"{r}x" for r in self.res_opts])
        grid.attach(Gtk.Label(label="Resolusi Render:", xalign=0), 0, 0, 1, 1)
        grid.attach(self.dd_res, 1, 0, 1, 1)

        self.disp_opts = ["windowed", "borderless", "fullscreen"]
        self.dd_disp = Gtk.DropDown.new_from_strings(["Windowed", "Borderless Fullscreen", "Fullscreen"])
        grid.attach(Gtk.Label(label="Mode Layar:", xalign=0), 0, 1, 1, 1)
        grid.attach(self.dd_disp, 1, 1, 1, 1)

        self.gmap_opts = [
            "a=b,b=a,x=y,y=x,l=leftshoulder,r=rightshoulder,zl=lefttrigger,zr=righttrigger,plus=start,minus=back,home=guide,up=dpup,down=dpdown,left=dpleft,right=dpright",
            "a=b,b=a,x=y,y=x,l=lefttrigger,r=righttrigger,zl=leftshoulder,zr=rightshoulder,plus=start,minus=back,home=guide,up=dpup,down=dpdown,left=dpleft,right=dpright",
        ]
        self.dd_gmap = Gtk.DropDown.new_from_strings([
            "PS3/PS4 Basara (L1=Nangkis, L2=Drive, R1=Skill 3, R2=Ougi)",
            "Dolphin Classic (L2=Nangkis, L1=Drive, R2=Skill 3, R1=Ougi)",
        ])
        grid.attach(Gtk.Label(label="Layout Gamepad:", xalign=0), 0, 2, 1, 1)
        grid.attach(self.dd_gmap, 1, 2, 1, 1)
        box.append(grid)

        self.chk_wide = Gtk.CheckButton(label="Widescreen 16:9")
        self.chk_fps = Gtk.CheckButton(label="Tampilkan FPS & Performa")
        self.chk_tex = Gtk.CheckButton(label="Custom Texture Replacement (Sin-Nohara / HD Packs)")
        self.chk_rumble = Gtk.CheckButton(label="Getaran Gamepad (Rumble)")
        for c in (self.chk_wide, self.chk_fps, self.chk_tex, self.chk_rumble):
            box.append(c)

        btn_save = Gtk.Button(label="Simpan Pengaturan ke Config.toml")
        btn_save.add_css_class("suggested-action")
        btn_save.connect("clicked", self._on_save_settings)
        box.append(btn_save)

        box.append(Gtk.Separator())
        util_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_bkp = Gtk.Button(label="Backup Save (ZIP)")
        btn_bkp.connect("clicked", self._on_backup_save)
        btn_nand = Gtk.Button(label="Folder Save Data")
        btn_nand.connect("clicked", lambda *_: self._open_dir(DATA_DIR / "NAND"))
        btn_gecko = Gtk.Button(label="Folder Gecko Codes")
        btn_gecko.connect("clicked", lambda *_: self._open_dir(DATA_DIR / "Gecko"))
        btn_logs = Gtk.Button(label="Folder Log")
        btn_logs.connect("clicked", lambda *_: self._open_dir(DATA_DIR / "Logs"))
        for b in (btn_bkp, btn_nand, btn_gecko, btn_logs):
            util_row.append(b)
        box.append(util_row)

        self.nb.append_page(box, Gtk.Label(label="Pengaturan & Save"))

    def _on_save_settings(self, *_):
        write_toml_value("video", "resolution_multiplier", self.res_opts[self.dd_res.get_selected()])
        write_toml_value("video", "display_mode", f'"{self.disp_opts[self.dd_disp.get_selected()]}"')
        write_toml_value("video", "widescreen", "true" if self.chk_wide.get_active() else "false")
        write_toml_value("video", "show_fps", "true" if self.chk_fps.get_active() else "false")
        write_toml_value("video", "texture_replacements", "true" if self.chk_tex.get_active() else "false")
        write_toml_value("controller", "rumble", "true" if self.chk_rumble.get_active() else "false")
        write_toml_value("input", "gamepad_map", f'"{self.gmap_opts[self.dd_gmap.get_selected()]}"')
        self.log(f"[config] Tersimpan ke {CONFIG_PATH}")

    def _on_backup_save(self, *_):
        nand = DATA_DIR / "NAND"
        if not nand.exists():
            self.log("[save] Folder NAND belum ada (mainkan & save sekali dulu).")
            return
        bkp_dir = DATA_DIR / "Backups"
        bkp_dir.mkdir(parents=True, exist_ok=True)
        out = bkp_dir / f"save-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in nand.rglob("*"):
                if p.is_file():
                    zf.write(p, p.relative_to(nand))
        self.log(f"[save] Backup tersimpan: {out}")

    def _open_dir(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(path)])

    def refresh_all(self):
        dvd = read_toml_value("paths", "dvd_root", "(belum dipilih)")
        self.lbl_disc.set_markup(f"<b>File Game (RVZ/ISO):</b> {GLib.markup_escape_text(dvd)}")

        ov = read_toml_value("paths", "overlay_roots", "[]")
        patch_name = "Jepang Asli (tanpa patch)"
        if "Riivolution/" in ov:
            m = re.search(r"Riivolution/([^/\"']+)", ov)
            if m:
                pid = m.group(1)
                pj = DATA_DIR / "Riivolution" / pid / "patch.json"
                if pj.exists():
                    info = json.loads(pj.read_text(encoding="utf-8"))
                    patch_name = f"{info.get('name', pid)} v{info.get('version', '')}"
                else:
                    patch_name = pid
        self.lbl_patch.set_markup(f"<b>Patch Aktif:</b> {GLib.markup_escape_text(patch_name)}")

        mp = DATA_DIR / "Mods" / "mods.json"
        mods = json.loads(mp.read_text(encoding="utf-8")).get("mods", []) if mp.exists() else []
        active_mods = sum(1 for m in mods if m.get("enabled", True))
        self.lbl_mods.set_markup(f"<b>Mod (.sb3umod):</b> {active_mods} aktif dari {len(mods)} terpasang")

        cur_res = read_toml_value("video", "resolution_multiplier", "1.0")
        self.dd_res.set_selected(self.res_opts.index(cur_res) if cur_res in self.res_opts else 2)
        cur_disp = read_toml_value("video", "display_mode", "windowed")
        self.dd_disp.set_selected(self.disp_opts.index(cur_disp) if cur_disp in self.disp_opts else 0)
        cur_gmap = read_toml_value("input", "gamepad_map", self.gmap_opts[0])
        self.dd_gmap.set_selected(1 if "l=lefttrigger" in cur_gmap else 0)
        self.chk_wide.set_active(read_toml_value("video", "widescreen", "true") == "true")
        self.chk_fps.set_active(read_toml_value("video", "show_fps", "true") == "true")
        self.chk_tex.set_active(read_toml_value("video", "texture_replacements", "false") == "true")
        self.chk_rumble.set_active(read_toml_value("controller", "rumble", "true") == "true")

        self._refresh_mods_list()


class LauncherApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.dezer04.sb3utage.linux", flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self):
        win = self.props.active_window or LauncherWindow(self)
        win.present()


if __name__ == "__main__":
    sys.exit(LauncherApp().run(sys.argv))
