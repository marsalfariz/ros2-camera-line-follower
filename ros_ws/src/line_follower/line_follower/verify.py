"""Run the straight, bend and line-loss checks using live ROS topics."""

import struct
import zlib

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import Float64, String

from .track import BENDS
from .verification import OdometrySample, Verification
from .vision import ENCODING_CHANNELS, line_offset


def write_camera_png(path, image):
    """Save a ROS image with its original pixels and a normal RGB color order."""
    channels = ENCODING_CHANNELS[image.encoding]
    raw = memoryview(image.data).cast('B')
    scanlines = bytearray()
    for row in range(image.height):
        scanlines.append(0)
        start = row * image.step
        if image.encoding == 'rgb8':
            scanlines.extend(raw[start:start + 3 * image.width])
            continue
        for col in range(image.width):
            pixel = start + col * channels
            if channels == 1:
                scanlines.extend((raw[pixel],) * 3)
            elif image.encoding.startswith('bgr'):
                scanlines.extend((raw[pixel + 2], raw[pixel + 1], raw[pixel]))
            else:
                scanlines.extend(raw[pixel:pixel + 3])

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', image.width, image.height, 8, 2, 0, 0, 0)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
                     + chunk(b'IDAT', zlib.compress(scanlines)) + chunk(b'IEND', b''))


class Verifier(Node):
    def __init__(self):
        super().__init__('line_follower_verifier')
        directory = self.declare_parameter('evidence_dir', '.').value
        self.verification = Verification(directory, self.get_logger().info)
        recent = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Odometry, '/odom', self.on_odom, recent)
        self.create_subscription(Twist, '/cmd_vel', self.on_command, recent)
        self.create_subscription(Float64, '/line_offset', self.on_offset, recent)
        self.create_subscription(String, '/line_state', self.on_state, recent)
        self.camera_snapshot = False
        self.create_subscription(Image, '/camera/image', self.on_camera, recent)
        self.create_timer(0.10, self.verification.sample)

    def on_camera(self, msg):
        self.verification.on_camera()
        odom = self.verification.odom
        if self.camera_snapshot or odom is None:
            return
        bend = BENDS[0]
        # Capture the entry to the first bend while a usable line is visible.
        if not bend.start_m + 0.25 <= odom.x < bend.start_m + 0.9:
            return
        if line_offset(msg.data, msg.width, msg.height, msg.step, msg.encoding) is None:
            return
        path = self.verification.directory / 'camera_bend_1.png'
        write_camera_png(path, msg)
        self.camera_snapshot = True
        self.get_logger().info(f'Saved camera frame: {path}')

    def on_odom(self, msg):
        position = msg.pose.pose.position
        twist = msg.twist.twist
        stamp = msg.header.stamp
        self.verification.on_odom(OdometrySample(
            stamp.sec + stamp.nanosec / 1e9, position.x, position.y,
            twist.linear.x, twist.angular.z,
        ))

    def on_command(self, msg):
        self.verification.on_command((msg.linear.x, msg.angular.z))

    def on_offset(self, msg):
        self.verification.on_offset(msg.data)

    def on_state(self, msg):
        self.verification.on_state(msg.data)


def main():
    rclpy.init()
    node = None
    try:
        node = Verifier()
        while rclpy.ok() and node.verification.result is None:
            rclpy.spin_once(node, timeout_sec=0.2)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            if node.verification.result is None:
                node.verification.finish(False, 'Simulation stopped before completing verification.')
            node.verification.csv_file.close()
            node.destroy_node()
        rclpy.try_shutdown()
