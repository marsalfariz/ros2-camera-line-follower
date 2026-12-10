import math
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import Float64, String

from . import line_control
from .track import FINISH_M, LOSS_ZONE_M
from .vision import ENCODING_CHANNELS, FRAME_TIMEOUT_S, observe_line


class LineFollower(Node):
    def __init__(self):
        super().__init__('line_follower')
        self.control = line_control.LineControl(
            speed=self.declare_parameter('speed_mps', line_control.DEFAULT_SPEED).value,
            kp=self.declare_parameter('proportional_gain', line_control.DEFAULT_KP).value,
            ki=self.declare_parameter('integral_gain', line_control.DEFAULT_KI).value,
            kd=self.declare_parameter('derivative_gain', line_control.DEFAULT_KD).value,
            max_yaw=self.declare_parameter('max_yaw_rad_s', line_control.DEFAULT_MAX_YAW).value,
        )
        self.finish_zone = False
        self.last_odom = -math.inf
        self.odom_stamp = 0.0
        self.camera_stamp = 0.0
        self.previous_state = None
        self.unsupported_encoding = None
        recent = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.cmd = self.create_publisher(Twist, '/cmd_vel', 1)
        self.observation = self.create_publisher(Float64, '/line_offset', recent)
        self.state = self.create_publisher(String, '/line_state', recent)
        self.create_subscription(Image, '/camera/image', self.on_frame, recent)
        self.create_subscription(Odometry, '/odom', self.on_odom, recent)
        self.create_timer(0.05, self.publish_velocity)

    def on_odom(self, msg):
        position = msg.pose.pose.position
        # Odometry only distinguishes the end of the known course from a line loss.
        self.finish_zone = LOSS_ZONE_M <= position.x <= FINISH_M + 0.30 and abs(position.y) < 0.30
        self.last_odom = time.monotonic()
        stamp = msg.header.stamp
        self.odom_stamp = stamp.sec + stamp.nanosec / 1e9

    def on_frame(self, msg):
        if msg.encoding not in ENCODING_CHANNELS:
            if msg.encoding != self.unsupported_encoding:
                self.get_logger().warning(f'Unsupported camera encoding: {msg.encoding}')
                self.unsupported_encoding = msg.encoding
            return
        now = time.monotonic()
        stamp = msg.header.stamp
        camera_stamp = stamp.sec + stamp.nanosec / 1e9
        if camera_stamp > 0:
            if camera_stamp <= self.camera_stamp or self.odom_stamp - camera_stamp > 0.30:
                return
            self.camera_stamp = camera_stamp
        line = observe_line(msg.data, msg.width, msg.height, msg.step, msg.encoding)
        at_finish = self.finish_zone and now - self.last_odom <= FRAME_TIMEOUT_S
        self.control.observe(line, now, at_finish=at_finish)
        self.observation.publish(Float64(data=line.offset if line is not None else math.nan))

    def publish_velocity(self):
        linear, angular = self.control.command(time.monotonic())
        command = Twist()
        command.linear.x = linear
        command.angular.z = angular
        self.cmd.publish(command)
        state = self.control.state
        self.state.publish(String(data=state))
        if state != self.previous_state:
            self.get_logger().info(f'Line control: {state}')
            self.previous_state = state


def main():
    rclpy.init()
    node = None
    try:
        node = LineFollower()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            if rclpy.ok():
                node.cmd.publish(Twist())
            node.destroy_node()
        rclpy.try_shutdown()
