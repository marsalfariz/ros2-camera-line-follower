# Validation

## Live Gazebo verification

Run `LIBGL_ALWAYS_SOFTWARE=1 bash ./run.sh verify gui` after building.
The start-to-finish forward span is 16.55 m, with four alternating bends.
The finish zone begins at x = 15.93 m.

| Check | Passing condition |
| --- | --- |
| Straight approach | Robot progresses into the first bend and records at least five detected samples at RMS error ≤ 0.12 m. |
| Four bends | Robot exits every bend and records at least five detected samples per bend at RMS error ≤ 0.12 m. |
| Line-loss stop | Robot loses the line in the finish zone, commands zero speed and yaw, and holds measured speed ≤ 0.015 m/s and yaw rate ≤ 0.08 rad/s for at least 1 s. |

Error is the distance from the wheel-odometry position to the sampled track
centerline. RMS includes odometry samples collected during vision losses,
and each section also reports the number of samples with a line detection.
The logged quantities and configured limits use SI units.
Wheel odometry can drift. Use the Gazebo view alongside those measurements.

| Evidence | Use |
| --- | --- |
| `result.json` | Outcome, per-bend RMS, detection counts, finish position and longest camera, command and odometry intervals |
| `tracking.csv` | Time, odometry, offset, tracking error, commands, control state and age of each input |
| `camera_bend_1.png` | Camera image captured while the robot enters the first bend |
| `track.sdf` and `launch.log` | Actual model and startup output for the recorded run |

## Offline checks

`validation/offline-camera-model.json` contains six runs using the production
detector and PID with a pinhole camera and ideal kinematic motion. Cases include
initial offsets of ±100 mm, 0.85 s of blank frames, 1.2 s without frames, and
a 5 Hz camera with a 0.06 rad/s steering bias. All six completed every bend
and stopped in the finish zone. Reproduce the check with NumPy installed:

```bash
python3 -B tools/check_camera_model.py
```

The model estimates floor pixels using the camera geometry from the SDF.
Gazebo rendering, bridge timing, and wheel slip require the live run. The prior
run at `evidence/verify-20261206-141035-F5Bx/` showed gaps of about five seconds
between logged samples and a Qt segmentation fault. The camera, command and
odometry ages are now logged independently to help distinguish the source of
future gaps. Closing the Gazebo viewer alone does not end verification.
