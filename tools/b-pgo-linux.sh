#!/usr/bin/env bash
# Profile-Guided Optimization (PGO) + ThinLTO build helper for Linux x86_64.
# Ported from tools/b-pgo.ps1.
#
# Usage:
#   tools/b-pgo-linux.sh gen      # Build instrumented binary in generated/linux-build-pgogen
#   tools/b-pgo-linux.sh run      # Run instrumented binary to collect .profraw during battles
#   tools/b-pgo-linux.sh merge    # Merge collected .profraw files into generated/b/pgo/linux.profdata
#   tools/b-pgo-linux.sh use      # Rebuild generated/linux-build with PGO (+ ThinLTO)
#   tools/b-pgo-linux.sh off      # Reset generated/linux-build back to plain Release build
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STEP="${1:-}"
JOBS="${JOBS:-4}"
TRANSLATED_JOBS="${TRANSLATED_JOBS:-2}"
THINLTO_JOBS="${THINLTO_JOBS:-2}"
USE_LTO="${USE_LTO:-ON}"

PGO_DIR="$ROOT/generated/b/pgo"
PROFDATA="$PGO_DIR/linux.profdata"
GEN_BD="$ROOT/generated/linux-build-pgogen"
MAIN_BD="$ROOT/generated/linux-build"

mkdir -p "$PGO_DIR"

configure_dir() {
    local bd="$1"; shift
    cmake \
      -S "$ROOT/runtime" \
      -B "$bd" \
      -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_COMPILER=clang \
      -DCMAKE_CXX_COMPILER=clang++ \
      -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=lld" \
      -DCMAKE_SHARED_LINKER_FLAGS="-fuse-ld=lld" \
      -DCMAKE_POLICY_DEFAULT_CMP0168=NEW \
      -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
      -DAURORA_DAWN_PROVIDER=package \
      -DAURORA_SDL3_PROVIDER=auto \
      -DAURORA_SDL3_LINKAGE=shared \
      -DMKW_TRANSLATED_COMPILE_JOBS="$TRANSLATED_JOBS" \
      "$@"
}

case "$STEP" in
  gen)
    echo "[pgo] Configuring instrumented build in $GEN_BD..."
    configure_dir "$GEN_BD" -DMKW_PGO=generate
    echo "[pgo] Building instrumented WiiCompiled ($JOBS cores, translated pool=$TRANSLATED_JOBS)..."
    cmake --build "$GEN_BD" --target WiiCompiled --parallel "$JOBS"
    echo "[pgo] Done! Now play busy battles with: tools/b-pgo-linux.sh run"
    ;;
  run)
    if [[ ! -x "$GEN_BD/WiiCompiled" ]]; then
      echo "Instrumented binary missing. Run: $0 gen" >&2
      exit 1
    fi
    export LLVM_PROFILE_FILE="$PGO_DIR/sb3utage-%p.profraw"
    export SB3UTAGE_DATA_DIR="${SB3UTAGE_DATA_DIR:-$MAIN_BD/UserData}"
    echo "[pgo] Collecting profile to $LLVM_PROFILE_FILE (play a busy battle, then quit)..."
    cd "$GEN_BD"
    exec "$GEN_BD/WiiCompiled" "${@:2}"
    ;;
  merge)
    shopt -s nullglob
    raws=("$PGO_DIR"/*.profraw)
    if [[ ${#raws[@]} -eq 0 ]]; then
      echo "No .profraw files in $PGO_DIR. Run '$0 run' first." >&2
      exit 1
    fi
    llvm-profdata merge -o "$PROFDATA" "${raws[@]}"
    ls -lh "$PROFDATA"
    echo "[pgo] Merged ${#raws[@]} profile(s). Next: $0 use"
    ;;
  use)
    if [[ ! -f "$PROFDATA" ]]; then
      echo "Missing $PROFDATA. Run '$0 merge' first." >&2
      exit 1
    fi
    echo "[pgo] Reconfiguring $MAIN_BD with PGO + ThinLTO=$USE_LTO (thinlto_jobs=$THINLTO_JOBS)..."
    configure_dir "$MAIN_BD" \
      -DMKW_PGO=use \
      -DMKW_PGO_PROFILE="$PROFDATA" \
      -DMKW_THINLTO="$USE_LTO" \
      -DMKW_THINLTO_JOBS="$THINLTO_JOBS"
    ninja -C "$MAIN_BD" -t clean >/dev/null
    cmake --build "$MAIN_BD" --target WiiCompiled --parallel "$JOBS"
    echo "[pgo] PGO build ready at $MAIN_BD/WiiCompiled"
    ;;
  off)
    configure_dir "$MAIN_BD" -DMKW_PGO=off -DMKW_THINLTO=OFF
    echo "[pgo] Reset to plain Release build. Rebuild with: tools/b-linux.sh build"
    ;;
  *)
    echo "Usage: $0 [gen|run|merge|use|off]" >&2
    exit 1
    ;;
esac
