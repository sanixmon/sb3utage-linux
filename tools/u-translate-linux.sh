#!/usr/bin/env bash
# Linux x86_64 PowerPC -> C++ translation pipeline for SB3Utage (S3HJ08).
# Equivalent of tools/u-translate.ps1.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
THREADS="${THREADS:-4}"
SHARDS_ONLY=0
if [[ "${1:-}" == "--shards-only" ]]; then
    SHARDS_ONLY=1
fi

export WII_ALLOW_UNSUPPORTED=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_NOLOGO=1

TR="$ROOT/translator/src/Translator.Cli/bin/Release/net8.0/Translator.Cli.dll"
LOGS="$ROOT/generated/b"
PROJECT="config/utage/recomp.yml"

mkdir -p "$LOGS" "$ROOT/generated/functions" "$ROOT/build/base"

if [[ ! -f "$TR" ]]; then
    echo "[translate] Building Translator.Cli..."
    dotnet build "$ROOT/translator/src/Translator.Cli/Translator.Cli.csproj" -c Release -m:"$THREADS"
fi

run_step() {
    local name="$1"; shift
    local start
    start=$(date +%s)
    echo "[translate] Running $name..."
    if ! dotnet "$TR" "$@" > "$LOGS/tr-$name.log" 2>&1; then
        echo "[translate] $name FAILED (tail of $LOGS/tr-$name.log):"
        tail -n 20 "$LOGS/tr-$name.log"
        return 1
    fi
    local end
    end=$(date +%s)
    echo "[translate] $name: OK ($((end - start)) s)"
}

cd "$ROOT"
if [[ "$SHARDS_ONLY" -eq 0 ]]; then
    run_step translate translate-recursive 0x80004050 \
        --project "$PROJECT" \
        --outdir generated/functions \
        --output-metadata generated/base_translation_output.json \
        --production-source-bundle generated/base_translation_sources.bin \
        --no-function-files --prune-stale --threads "$THREADS"

    # Utage has no RELs, so manifest failure is expected and skipped (same as u-translate.ps1).
    run_step manifest emit-base-manifest \
        --project "$PROJECT" \
        --out build/base \
        --functions-dir generated/functions \
        --translation-output-metadata generated/base_translation_output.json \
        --region J || echo "[translate] manifest skipped (no RELs)"

    run_step data-init generate-data-init --project "$PROJECT"
fi

run_step shards emit-build-shards \
    --project "$PROJECT" \
    --base-metadata generated/base_translation_output.json \
    --base-functions-dir generated/functions \
    --native-source-dir runtime/src \
    --out generated/build_shards

echo "[translate] Done."
