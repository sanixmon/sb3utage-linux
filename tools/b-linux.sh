#!/usr/bin/env bash
# Linux x86_64 build & run helper for SB3Utage (S3HJ08).
# Equivalent of tools/b-win.ps1.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BD="$ROOT/generated/linux-build"
LOGS="$ROOT/generated/b"
EXE="$BD/WiiCompiled"

MODE="${1:-build}"
JOBS="${JOBS:-4}"
TRANSLATED_JOBS="${TRANSLATED_JOBS:-2}"

mkdir -p "$LOGS"

case "$MODE" in
  configure)
    echo "[linux] Configuring in $BD (jobs=$JOBS, translated_jobs=$TRANSLATED_JOBS)..."
    cmake \
      -S "$ROOT/runtime" \
      -B "$BD" \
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
      2>&1 | tee "$LOGS/linux-configure.log"
    ;;
  build)
    echo "[linux] Building WiiCompiled with $JOBS cores (translated pool=$TRANSLATED_JOBS)..."
    cmake --build "$BD" --target WiiCompiled --parallel "$JOBS" -- -k 0 \
      2>&1 | tee "$LOGS/linux-build.log"
    ;;
  run)
    if [[ ! -x "$EXE" ]]; then
      echo "Binary not found: $EXE" >&2
      exit 1
    fi
    if [[ ! -f "$BD/portable.txt" ]]; then
      echo "SB3Utage Linux portable mode: user data and logs in UserData" > "$BD/portable.txt"
    fi
    cd "$BD"
    exec "$EXE" "${@:2}"
    ;;
  *)
    echo "Usage: $0 [configure|build|run]" >&2
    exit 1
    ;;
esac
