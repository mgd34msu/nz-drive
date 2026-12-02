#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_FILE="$SCRIPT_DIR/NZDrive/NZDrive.uproject"

UE5_DIR="${UE5_ROOT:-}"
if [[ -z "$UE5_DIR" ]]; then
    for cand in \
        "$HOME/UnrealEngine-5.9" \
        "$HOME/UnrealEngine-5.5" \
        "$HOME/UnrealEngine" \
        "$HOME/Linux_Unreal_Engine_5"* \
        "/opt/unreal-engine"; do
        if [[ -x "$cand/Engine/Binaries/Linux/UnrealEditor" ]]; then
            UE5_DIR="$cand"
            break
        fi
    done
fi

if [[ -z "$UE5_DIR" || ! -x "$UE5_DIR/Engine/Binaries/Linux/UnrealEditor" ]]; then
    echo "Unreal Engine 5.9 Linux not found. Set UE5_ROOT or install to ~/UnrealEngine-5.9"
    exit 1
fi

MODE="play"
EXTRA_ARGS=()
for arg in "$@"; do
    case "$arg" in
        --editor) MODE="editor" ;;
        --setup)  MODE="setup" ;;
        --play)   MODE="play" ;;
        *)        EXTRA_ARGS+=("$arg") ;;
    esac
done

echo "[NZ-DRIVE UE5] Using Unreal Engine at: $UE5_DIR"

if [[ "$MODE" == "setup" ]]; then
    echo "[NZ-DRIVE UE5] Building NZDriveEditor C++ target..."
    "$UE5_DIR/Engine/Build/BatchFiles/Linux/Build.sh" NZDriveEditor Linux Development \
        -Project="$PROJECT_FILE" -WaitMutex -FromMsBuild
    echo "[NZ-DRIVE UE5] Rebuilding 1:1 Queenstown & Southern Alps world offscreen..."
    rm -f "$SCRIPT_DIR/NZDrive/Content/Maps/Queenstown_CrownRange.umap"
    "$UE5_DIR/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJECT_FILE" \
        -ExecutePythonScript="$SCRIPT_DIR/NZDrive/Content/Python/setup_nz_world.py" \
        -RenderOffscreen -unattended -nop4 -nosplash
    echo "[NZ-DRIVE UE5] World assembly complete! Launching game..."
    MODE="play"
fi

if [[ "$MODE" == "editor" ]]; then
    echo "[NZ-DRIVE UE5] Launching Unreal Editor 5.9 (Vulkan SM6)..."
    exec "$UE5_DIR/Engine/Binaries/Linux/UnrealEditor" "$PROJECT_FILE" -vulkan "${EXTRA_ARGS[@]}"
else
    echo "[NZ-DRIVE UE5] Launching NZ-DRIVE Queenstown & Southern Alps (Standalone Playable -game)..."
    exec "$UE5_DIR/Engine/Binaries/Linux/UnrealEditor" "$PROJECT_FILE" \
        /Game/Maps/Queenstown_CrownRange -game -windowed -ResX=1600 -ResY=900 -vulkan "${EXTRA_ARGS[@]}"
fi
