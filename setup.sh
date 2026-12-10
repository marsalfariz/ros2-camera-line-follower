#!/usr/bin/env bash
set -eo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
workspace="${LINE_FOLLOWER_BUILD_DIR:-$HOME/.local/share/ros-line-follower-curves}"
export LANG=C.UTF-8 LC_ALL=C.UTF-8

if [[ ! -r /etc/os-release ]]; then
    echo "Could not identify the Linux distribution." >&2
    exit 1
fi
source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_CODENAME:-}" != jammy ]]; then
    echo "ROS 2 Humble requires Ubuntu 22.04 (Jammy) for this setup." >&2
    exit 1
fi
architecture="$(dpkg --print-architecture)"
case "$architecture" in
    amd64|arm64) ;;
    *)
        printf 'Ubuntu package architecture %s is unsupported. Use Ubuntu 22.04 amd64 or arm64.\n' "$architecture" >&2
        exit 1
        ;;
esac

mkdir -p "$workspace" "$project/evidence"
log="$(mktemp "$project/evidence/setup-$(date +%Y%m%d-%H%M%S)-XXXX.log")"
echo "Setup log: $log"

install_ros_source() (
    local_release="$(curl -fsSL --connect-timeout 15 --retry 3 https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"])')"
    asset="$(mktemp -d)"
    trap 'rm -f -- "$asset/ros2-apt-source.deb"; rmdir -- "$asset"' EXIT
    curl -fsSL --connect-timeout 15 --retry 3 -o "$asset/ros2-apt-source.deb" \
        "https://github.com/ros-infrastructure/ros-apt-source/releases/download/$local_release/ros2-apt-source_${local_release}.jammy_all.deb"
    "${as_root[@]}" dpkg -i "$asset/ros2-apt-source.deb"
)

has_install_candidate() {
    local candidate
    candidate="$(apt-cache policy "$1" | awk '$1 == "Candidate:" { print $2 }')"
    [[ -n "$candidate" && "$candidate" != '(none)' ]]
}

run_apt() {
    local status=0
    local options=(-o Acquire::Retries=3 -o DPkg::Lock::Timeout=120)
    if "${as_root[@]}" apt-get "${options[@]}" "$@" 2>&1 | tee "$apt_output"; then
        return 0
    else
        status=${PIPESTATUS[0]}
    fi
    if grep -qi 'dpkg was interrupted' "$apt_output"; then
        echo 'Resume interrupted package configuration and retry once.'
        "${as_root[@]}" dpkg --configure -a || return
        "${as_root[@]}" apt-get "${options[@]}" "$@"
    elif grep -qi 'could not get lock' "$apt_output"; then
        echo 'Another package manager briefly held a lock. Waiting 10 seconds before retrying.'
        sleep 10
        "${as_root[@]}" apt-get "${options[@]}" "$@"
    else
        return "$status"
    fi
}

install_and_build() (
    printf 'Detected Ubuntu 22.04 package architecture: %s\n' "$architecture"
    local packages=(
        ros-humble-ros-base ros-humble-ros-gz
        ros-humble-image-tools ros-humble-rmw-cyclonedds-cpp
        ros-humble-sensor-msgs ros-humble-nav-msgs
        ros-humble-geometry-msgs ros-humble-std-msgs
        python3-colcon-common-extensions python3-numpy
    )
    local missing=() package as_root=() apt_output
    for package in "${packages[@]}"; do
        if [[ "$(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true)" != 'install ok installed' ]]; then
            missing+=("$package")
        fi
    done

    if (( ${#missing[@]} )); then
        printf 'Missing packages: %s\n' "${missing[*]}"
        if (( EUID != 0 )); then
            command -v sudo >/dev/null || { echo 'Install sudo or ask your Linux administrator to install the packages.' >&2; return 1; }
            as_root=(sudo)
            sudo -v
        fi
        apt_output="$(mktemp)"
        trap 'rm -f -- "$apt_output"' EXIT
        run_apt update
        run_apt install -y --no-remove ca-certificates curl software-properties-common
        "${as_root[@]}" add-apt-repository -y -n universe
        for package in "${missing[@]}"; do
            if [[ "$package" == ros-humble-* ]] && ! has_install_candidate "$package" &&
               [[ "$(dpkg-query -W -f='${Status}' ros2-apt-source 2>/dev/null || true)" != 'install ok installed' ]]; then
                install_ros_source
                break
            fi
        done
        run_apt update
        local unavailable=()
        for package in "${missing[@]}"; do
            if ! has_install_candidate "$package"; then
                unavailable+=("$package")
            fi
        done
        if (( ${#unavailable[@]} )); then
            printf 'No APT candidate for Ubuntu 22.04 %s: %s\n' "$architecture" "${unavailable[*]}" >&2
            echo 'Check that Ubuntu Universe and the official ROS 2 Jammy repository are reachable.' >&2
            return 1
        fi
        run_apt install -y --no-remove "${missing[@]}"
    else
        echo 'All required packages are already installed.'
    fi

    source /opt/ros/humble/setup.bash
    cd "$workspace"
    colcon --log-base "$workspace/log" build \
        --base-paths "$project/ros_ws/src" \
        --build-base "$workspace/build" --install-base "$workspace/install"
    source "$workspace/install/local_setup.bash"

    printf '\nUbuntu: %s\nROS: %s\n' "$PRETTY_NAME" "$ROS_DISTRO"
    ign gazebo --versions
    ros2 pkg executables line_follower
    dpkg-query -W "${packages[@]}"
)

install_and_build 2>&1 | tee "$log"
