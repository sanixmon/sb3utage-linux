#!/usr/bin/env bash
# SB3Utage Linux x86_64 unified CLI & Launcher entrypoint.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
BD="$ROOT/generated/linux-build"
EXE="$BD/WiiCompiled"
DATA_DIR="${SB3UTAGE_DATA_DIR:-$BD/UserData}"

case "${1:-}" in
  --launcher|--gui)
    shift
    exec python3 "$ROOT/tools/sb3utage-launcher-linux.py" "$@"
    ;;
  --no-mods)
    shift
    python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" rebuild --no-mods
    ;;
  --modstudio)
    PORT="${2:-8765}"
    echo "[modstudio] Starting local server on http://localhost:$PORT/modstudio/"
    (sleep 1 && xdg-open "http://localhost:$PORT/modstudio/" >/dev/null 2>&1 || true) &
    exec node "$ROOT/tools/modstudio/serve.mjs" "$PORT"
    ;;
  --patches)
    exec python3 "$ROOT/tools/u-patch-linux.py" --list
    ;;
  --install-patch)
    shift
    python3 "$ROOT/tools/u-patch-linux.py" --install "${1:?Specify patch id: desc|full|full-sn}" --data-dir "$DATA_DIR" "${@:2}"
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" rebuild
    ;;
  --disable-patch)
    shift
    python3 "$ROOT/tools/u-patch-linux.py" --disable --data-dir "$DATA_DIR"
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" rebuild
    ;;
  --mods)
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" list
    ;;
  --install-mod)
    shift
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" install "${1:?Specify .sb3umod file}"
    ;;
  --enable-mod)
    shift
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" enable "${1:?Specify mod id}"
    ;;
  --disable-mod)
    shift
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" disable "${1:?Specify mod id}"
    ;;
  --remove-mod)
    shift
    exec python3 "$ROOT/tools/u-mod-linux.py" --data-dir "$DATA_DIR" remove "${1:?Specify mod id}"
    ;;
  --pgo)
    shift
    exec "$ROOT/tools/b-pgo-linux.sh" "$@"
    ;;
  --help|-h)
    cat << 'EOF'
SB3Utage Linux x86_64 (Sengoku Basara 3 Utage, S3HJ08)

Usage:
  sb3utage                         Launch the game directly
  sb3utage --launcher              Open GTK4 Desktop Launcher (Play, Patches, Mods, Settings, Saves)
  sb3utage --no-mods               Launch the game without active .sb3umod mods
  sb3utage --modstudio [port]      Launch SB3U Mod Studio locally in browser (default port 8765)

  sb3utage --patches               List Indonesian translation patches
  sb3utage --install-patch <id>    Download & install patch (desc, full, full-sn)
  sb3utage --disable-patch         Revert to original Japanese text

  sb3utage --mods                  List installed .sb3umod mods
  sb3utage --install-mod <file>    Install & activate a .sb3umod package
  sb3utage --enable-mod <id>       Enable an installed mod
  sb3utage --disable-mod <id>      Disable an installed mod
  sb3utage --remove-mod <id>       Remove an installed mod

  sb3utage --pgo <gen|run|merge|use|off>   Profile-Guided Optimization + ThinLTO build pipeline

In-game Hotkeys:
  F10     Settings Overlay (Save States 5 slots, Cheats, Gecko, Kamera Atas, Colors/FXAA, Gamepad)
  F5/F9   Quick Save / Quick Load active Save State slot
  F6      Toggle Target Lock-On
  F7/F8   Battle Camera Distance closer / farther
  F11     Toggle Borderless Fullscreen
EOF
    exit 0
    ;;
esac

if [[ ! -x "$EXE" ]]; then
  echo "Binary not found: $EXE" >&2
  exit 1
fi

export SB3UTAGE_DATA_DIR="$DATA_DIR"
cd "$BD"
exec "$EXE" "$@"
