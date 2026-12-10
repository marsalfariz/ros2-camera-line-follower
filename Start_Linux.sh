#!/usr/bin/env bash
set -euo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
mode="${1:-demo}"

wslg_ready() {
    [[ -S /mnt/wslg/.X11-unix/X0 && -S /tmp/.X11-unix/X0 ]]
}

if [[ "$mode" == --check-wslg && $# == 1 ]]; then
    for ((attempt = 1; attempt <= 10; attempt++)); do
        if wslg_ready; then
            printf 'WSLG: ready (display :0).\n'
            exit 0
        fi
        if [[ -S /mnt/wslg/.X11-unix/X0 ]]; then
            if [[ ! -e /tmp/.X11-unix && ! -L /tmp/.X11-unix ]]; then
                ln -sT -- /mnt/wslg/.X11-unix /tmp/.X11-unix 2>/dev/null || true
            elif [[ -d /tmp/.X11-unix && ! -e /tmp/.X11-unix/X0 && ! -L /tmp/.X11-unix/X0 ]]; then
                ln -sT -- /mnt/wslg/.X11-unix/X0 /tmp/.X11-unix/X0 2>/dev/null || true
            fi
            if wslg_ready; then
                printf 'WSLG: ready after restoring the missing X11 socket link.\n'
                exit 0
            fi
        fi
        if (( attempt < 10 )); then sleep 1; fi
    done
    if [[ -S /mnt/wslg/.X11-unix/X0 ]]; then
        printf 'WSLG: the X0 socket exists in /mnt/wslg, but Ubuntu cannot see it in /tmp/.X11-unix.\n'
    elif [[ -r /mnt/wslg/versions.txt ]]; then
        printf 'WSLG: mounted, but its X0 display socket has not started.\n'
    else
        printf 'WSLG: the graphical system is not mounted in this Ubuntu instance.\n'
    fi
    exit 4
fi

case "$mode" in
    demo|verify|verify-headless|setup-only) ;;
    *) echo "Usage: bash Start_Linux.sh [demo|verify|verify-headless|setup-only]" >&2; exit 2 ;;
esac
if (( $# > 1 )); then
    echo "Usage: bash Start_Linux.sh [demo|verify|verify-headless|setup-only]" >&2
    exit 2
fi

source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 22.04 ]]; then
    echo "This installer requires Ubuntu 22.04 (Jammy)." >&2
    exit 1
fi

workspace="${LINE_FOLLOWER_BUILD_DIR:-$HOME/.local/share/ros-line-follower-curves}"
mkdir -p -- "$workspace"
exec 8>"$workspace/wizard.lock"
if ! flock -n 8; then
    echo "Another setup or launch wizard is already running. Use its existing terminal." >&2
    exit 1
fi

printf '\nChecking ROS 2 Humble, Gazebo Fortress, bridge, and camera viewer.\n'
printf 'Ubuntu may ask for your sudo password if packages need to be installed.\n'
bash "$project/setup.sh"
if [[ "$mode" == setup-only ]]; then
    exit 0
fi
if grep -qi microsoft /proc/sys/kernel/osrelease; then
    export LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-1}"
    if wslg_ready; then export DISPLAY=:0; fi
fi
if [[ "$mode" == verify-headless ]]; then
    exec bash "$project/run.sh" verify headless
fi
if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    printf 'No graphical session detected. Running without windows.\n'
else
    printf 'Opening Gazebo and the live camera preview. Keep this terminal open.\n'
fi
exec bash "$project/run.sh" "$mode" auto
