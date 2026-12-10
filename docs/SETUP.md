# Setup and operation

## Requirements

- Windows 11 or Windows 10 build 19044+, x64 or ARM64, with hardware virtualization
  available for WSL 2. An administrator must approve first-time WSL installation.
- On native Linux, use Ubuntu 22.04 Desktop x64 (`amd64`) or ARM64
  (`arm64`, reported as `aarch64` by `uname -m`) with access to sudo.
- On ARM64, Gazebo Fortress is supported upstream on a best-effort basis.
  GUI availability depends on the machine's graphics drivers and desktop session.
- Ubuntu 22.04, either native or Ubuntu-22.04 under WSL 2.
- ROS 2 Humble and Gazebo Fortress with the ROS–Gazebo bridge.
- ROS 2 image tools and Cyclone DDS, installed by `setup.sh` when missing.
- For the GUI under WSL, use WSLg on Windows. The launcher sets software rendering.
- Setup uses Ubuntu package installation with sudo when dependencies are missing.

## First launch

Clone this repository or extract the entire ZIP to a writable folder.
The first run needs internet access for Microsoft, Ubuntu, and ROS packages.

On Windows, double-click `Start_Windows.cmd`. The launcher checks WSL and
validates the installed Ubuntu release. It can reuse Ubuntu Jammy under an
eligible distribution name, convert that instance to WSL 2, or install Jammy
alongside a different release. If the standard Ubuntu-22.04 name is occupied
by a different release, it requests a separate Robotika-Jammy instance.
It tries the alternate download source if WSL or Ubuntu downloads fail.

Approve the Windows administrator prompt when requested. If Ubuntu asks for a
username and password, create them there and type `exit` at the Ubuntu shell.
If Windows requests a restart, reopen the same launcher afterward.

On Ubuntu Desktop, keep `Start_Linux.desktop` in the extracted project folder
and allow launching it when your desktop requests trust. For a file manager
that hides or opens application launchers as text, open Terminal in the
extracted folder and run `bash ./Start_Linux.sh`. The sudo prompt uses your
Ubuntu password and appears only when system packages need installation.

### Windows graphical startup

The wizard waits for WSLg and repairs a missing X11 socket link when it can do
so without replacing an existing path. If WSLg was disabled in `.wslconfig`,
it offers to back up that file and enable GUI apps. If restarting WSL is needed,
save your work in all WSL sessions before accepting the restart prompt.
If the display still fails, choose headless verification to produce results.

On Ubuntu, the installer checks APT package availability, retries downloads,
waits for an active package manager where supported, and can resume an
interrupted dpkg configuration before retrying the original command.

| Mode | Windows command from the project folder | Ubuntu command from the project folder |
| --- | --- | --- |
| Demo with camera preview | `.\Start_Windows.cmd` | `bash ./Start_Linux.sh` |
| Verification with results | `.\Start_Windows.cmd verify` | `bash ./Start_Linux.sh verify` |
| Verification without GUI windows | `.\Start_Windows.cmd verify-headless` | `bash ./Start_Linux.sh verify-headless` |
| Install and build only | `.\Start_Windows.cmd setup-only` | `bash ./Start_Linux.sh setup-only` |

[Microsoft WSL installation guide](https://learn.microsoft.com/windows/wsl/install)
[Microsoft WSLg requirements](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps)
[Gazebo Fortress platform support](https://gazebosim.org/docs/fortress/install/)

## Build and run

From the folder containing `run.sh`:

```bash
bash ./setup.sh
LIBGL_ALWAYS_SOFTWARE=1 bash ./run.sh verify gui
```

The build lives in `~/.local/share/ros-line-follower-curves` by default.
`LINE_FOLLOWER_BUILD_DIR` can select a different build directory. Re-run setup
after editing source or the world template. When the dependencies are already
installed, setup builds directly.

Demo mode keeps the window open after the robot stops. Verification mode
runs the same controller and logs a measurement, then exits when the test
finishes or times out. Start a single project instance per ROS domain.

## View what the robot sees

The camera opens automatically in GUI mode, already connected to
`/camera/image`. If you close it, reopen it from a second Ubuntu terminal.
Use the same ROS domain and middleware as the running project.

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=74 ROS_LOCALHOST_ONLY=1 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
ros2 run image_tools showimage --ros-args -r image:=/camera/image -p reliability:=best_effort
```

To inspect the incoming frame rate and controller state, run these from a
terminal with the same exports. Stop each command with Ctrl+C.

```bash
ros2 topic hz /camera/image
ros2 topic echo /line_state --qos-reliability best_effort
```

At the first bend, a verification run saves `camera_bend_1.png` when a usable
line is detected in the image.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| WSL reports `Access is denied` from a managed terminal | Open Ubuntu-22.04 from Windows, or use the project's launcher from File Explorer. |
| WSL reports `0x80370102` or a hypervisor feature error | Check hardware virtualization in UEFI and the Windows Virtual Machine Platform feature. A guest VM may require nested virtualization on its host. |
| Black or broken Gazebo window | Keep `LIBGL_ALWAYS_SOFTWARE=1` and check that WSLg is available. The simulator, verifier and camera preview can continue after the Gazebo viewer closes. Try `verify headless` to run without GUI processes. |
| Package or launcher missing | Run `bash ./setup.sh` in this project, then retry. |
| Camera freezes or has long gaps | Check `ros2 topic hz /camera/image` and the `camera` statistics in `result.json`. `waiting_for_camera` means the input expired. Try `verify headless` to isolate the GUI's rendering load. |
| Robot stops early | Check the state in `tracking.csv`. `line_not_found` means the timed sweep ended without a detection. Compare the camera frame and tracking error near that point. |

[Gazebo and ROS installation guidance](https://gazebosim.org/docs/fortress/ros_installation/)
