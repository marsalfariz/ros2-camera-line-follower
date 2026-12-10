# Architecture

The camera is the line sensor. The controller consumes pixels from Gazebo and
writes velocity commands. The verifier observes the run independently.

```mermaid
flowchart LR
    W["Gazebo world and robot"] -->|"RGB frames"| B["ROS–Gazebo bridge"]
    B -->|"/camera/image"| C["Vision and control"]
    B -->|"/camera/image"| P["Live camera preview"]
    C -->|"/cmd_vel"| B
    B -->|"Drive command"| W
    B -->|"/odom"| V["Run verifier"]
    B -->|"/odom: finish gate"| C
    C -->|"/line_offset and /line_state"| V
    V --> E["CSV, result and camera frame"]
```

| ROS topic | Type | Purpose |
| --- | --- | --- |
| `/camera/image` | `sensor_msgs/msg/Image` | Camera input and evidence frame |
| `/cmd_vel` | `geometry_msgs/msg/Twist` | Linear speed and yaw rate |
| `/odom` | `nav_msgs/msg/Odometry` | Wheel odometry for tracking checks and the finish gate |
| `/line_offset` | `std_msgs/msg/Float64` | Normalized offset from the detected stripe |
| `/line_state` | `std_msgs/msg/String` | Tracking, acquisition, search, unavailable camera or finish |

The SDF mounts a 160 × 120 RGB camera 18 cm in front of the chassis origin and
15.5 cm above it, pitched down by about 54°. It targets 20 frames/s in
simulation. A small housing marks its position in Gazebo.
Its horizontal field of view is 1.32 rad (about 76°).

The detector connects dark runs across several image rows and estimates an
offset with more weight near 70% of image height. If the stripe reaches the
edge, the detector retains its direction and the controller limits forward motion.

The camera error drives a PID controller with default gains Kp = 1.20,
Ki = 0.08, and Kd = 0.18. The derivative and measurement are filtered, the
integral is bounded to limit windup, and the yaw command ramps at up to
1.8 rad/s². The speed is up to 0.125 m/s and yaw is limited to ±0.62 rad/s.
The robot corrects in place when the stripe is far from the image centre.

Two fresh images without a stripe trigger an in-place sweep toward the last
observed side and then across the other side. Search runs at up to 0.48 rad/s
for at most 7.6 s while camera frames keep arriving. Two consecutive detections
restore tracking. Camera silence longer than 0.45 s forces zero velocity.
Inside the finish zone, two blank frames latch the stop. Odometry provides the
finish gate and a simulation timestamp to reject older camera frames. The
steering error itself comes from the stripe in the camera.

The launcher defaults to Cyclone DDS on localhost and depth-one queues on
control and telemetry paths. Image subscriptions use best effort. The Gazebo
server, Gazebo viewer and image viewer run as separate processes. GUI mode
remaps the ROS image viewer directly to `/camera/image`.

[Gazebo Fortress server and viewer options](https://gazebosim.org/docs/fortress/getstarted/)

| Component | Source |
| --- | --- |
| Line geometry and sampled centerline | `line_follower/track.py` |
| Floor, robot, camera and drive | `worlds/track.sdf.in` |
| Camera stripe detection | `line_follower/vision.py` |
| PID, search and stop conditions | `line_follower/line_control.py` |
| ROS controller and topics | `line_follower/controller.py` |
| Verification and camera evidence | `line_follower/verify.py` and `line_follower/verification.py` |

Package paths above are relative to `ros_ws/src/line_follower/`.
