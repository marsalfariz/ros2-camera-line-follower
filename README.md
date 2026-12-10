# ROS 2 Camera Line Follower

A differential-drive robot follows a black line on a white track in Gazebo
Fortress. A simulated downward-facing camera provides the steering input. The
controller slows on bends, searches in place when the line disappears, and
stops when the line ends in the finish zone. The default launch opens Gazebo
and a separate live camera preview.

![Top-down plot of the four-bend course and finish zone](docs/track.svg)

## Quick start

Clone or download this repository and open its root folder. The first run
needs internet access to install missing dependencies.

### Windows

Use Windows 11 or Windows 10 build 19044+ with hardware virtualization enabled.
Open `Start_Windows.cmd` from File Explorer, or run it from PowerShell:

```powershell
.\Start_Windows.cmd
```

The launcher checks WSL, selects an Ubuntu 22.04 instance or installs one
alongside other distributions, and converts the selected instance to WSL 2
when necessary. Approve Windows and Ubuntu prompts as they appear. If Windows
requests a restart, reopen the same launcher afterward.

### Ubuntu

Use Ubuntu 22.04 (Jammy) on x64 or ARM64. In a terminal at the repository root,
run:

```bash
bash ./Start_Linux.sh
```

The script installs missing ROS 2 Humble and Gazebo Fortress packages, builds
the workspace, and starts the demo. The Windows launcher uses this same Linux
entry point inside WSL.

### Launch modes

| Mode | Windows PowerShell | Ubuntu terminal | Result |
| --- | --- | --- | --- |
| Demo | `.\Start_Windows.cmd` | `bash ./Start_Linux.sh` | Gazebo and the live camera preview |
| Verify | `.\Start_Windows.cmd verify` | `bash ./Start_Linux.sh verify` | A scored run with GUI and telemetry |
| Headless verification | `.\Start_Windows.cmd verify-headless` | `bash ./Start_Linux.sh verify-headless` | A scored run without GUI windows |
| Setup only | `.\Start_Windows.cmd setup-only` | `bash ./Start_Linux.sh setup-only` | Dependency installation and build |

Keep the launch terminal open while the demo is running. Press **Ctrl+C** to
stop it. For first-run prompts and common display errors, see the [setup guide](docs/SETUP.md).

## Repository structure

```text
.
├── Start_Windows.cmd          Windows entry point
├── Start_Linux.sh             Linux and WSL entry point
├── setup.sh / run.sh          Dependency build and simulation launch
├── ros_ws/src/line_follower/  ROS 2 Python package
│   ├── launch/                Gazebo, bridge, controller and verifier launch
│   ├── line_follower/         Vision, PID, track generation and verification
│   ├── worlds/                Gazebo SDF world template
│   └── package.xml            ROS package dependencies
├── tools/                     Windows setup and offline camera checks
├── validation/                Recorded offline model results
└── docs/                      Setup, design and validation references
```

Each local run creates an ignored `evidence/` directory for logs, metrics,
and generated simulation files.

## System design

```mermaid
flowchart LR
    G["Gazebo robot and track"] -->|Camera and wheel odometry| B["ROS–Gazebo bridge"]
    B -->|Camera frames| C["Stripe detector and PID"]
    C -->|Velocity command| B
    B -->|Drive command| G
    B -->|Camera frames| P["Live preview"]
    B -->|Odometry| V["Verifier"]
    C -->|Tracking state| V
```

1. The camera produces 160 × 120 RGB frames at a target rate of 20 Hz. The
   detector estimates the stripe offset from dark runs across image rows.
2. A filtered PID controller uses that offset to adjust yaw and reduce forward
   speed on bends. If the stripe disappears outside the finish zone, the robot
   sweeps in place to reacquire it. Stale camera frames trigger a stop.
3. The bridge passes velocity commands to the simulated wheels. Odometry gates
   the finish stop and supports verification. Steering uses the camera offset.
4. Verification checks the straight and four bends, then checks whether the
   robot stops in the finish zone. The preview subscribes to the same images
   as the controller.

| ROS topic | Type | Role |
| --- | --- | --- |
| `/camera/image` | `sensor_msgs/msg/Image` | Frames for the detector and preview |
| `/cmd_vel` | `geometry_msgs/msg/Twist` | Forward speed and yaw command |
| `/odom` | `nav_msgs/msg/Odometry` | Finish gate and tracking measurements |
| `/line_offset` | `std_msgs/msg/Float64` | Normalized camera offset |
| `/line_state` | `std_msgs/msg/String` | Tracking, search, camera timeout, or finish state |

See the [architecture notes](docs/ARCHITECTURE.md) for camera geometry, PID
gains and topic details.

## Verify and inspect a run

Run either verification mode and wait for the result. In `evidence/verify-*/`,
use `result.json` for the verdict and per-bend metrics, `tracking.csv` for
time-series telemetry, and `launch.log` to diagnose startup and timing issues.
The verifier saves `camera_bend_1.png` when a usable frame is available.

Six [offline camera-model cases](validation/offline-camera-model.json) passed,
including short line loss and camera timeout. A full verification run in
Gazebo is required to assess rendering, timing, and wheel odometry together.
See the [validation guide](docs/VALIDATION.md) for thresholds and metrics.

## Documentation

- [Setup and troubleshooting](docs/SETUP.md)
- [Architecture and ROS topics](docs/ARCHITECTURE.md)
- [Validation and evidence](docs/VALIDATION.md)
- [Project guide PDF](docs/Project_Guide.pdf)
