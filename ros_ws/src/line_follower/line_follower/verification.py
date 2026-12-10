"""Run the straight, bend and line-loss checks using live ROS topics."""

import csv
import json
import math
from pathlib import Path
import time

from typing import NamedTuple

from .track import BENDS, LOSS_ZONE_M, TURN_END_M, TURN_START_M, centerline, distance_to_track
from .vision import FRAME_TIMEOUT_S


MAX_RMS_ERROR_M = 0.12
MIN_SECTION_SAMPLES = 5
VERIFICATION_TIMEOUT_S = 300


class OdometrySample(NamedTuple):
    stamp_s: float
    x: float
    y: float
    linear: float
    angular: float


class Verification:
    def __init__(self, directory, log_info):
        self.directory = Path(directory)
        self.log_info = log_info
        self.points = centerline()
        self.start = time.monotonic()
        self.odom = self.command = self.offset = None
        self.odom_received = self.command_received = self.offset_received = -math.inf
        self.last_camera = None
        self.first_camera = None
        self.camera_frames = self.line_frames = self.detected_frames = self.searches = 0
        self.max_camera_gap = 0.0
        self.max_odom_gap = self.max_command_gap = 0.0
        self.control_state = 'waiting_for_camera'
        self.samples = {'straight': [], 'turns': []}
        self.bend_samples = [[] for _ in BENDS]
        self.furthest_x = 0.0
        self.stop_since = None
        self.result = None
        self.saw_line = False
        self.csv_file = (self.directory / 'tracking.csv').open('w', newline='', encoding='utf-8')
        self.writer = csv.writer(self.csv_file)
        self.writer.writerow([
            'wall_s', 'odom_sim_s', 'x_m', 'y_m', 'tracking_error_m',
            'line_offset', 'cmd_linear_mps', 'cmd_angular_rad_s',
            'odom_linear_mps', 'odom_angular_rad_s',
            'control_state', 'camera_age_s',
            'odom_age_s', 'command_age_s', 'line_age_s',
        ])

    def on_odom(self, msg):
        now = time.monotonic()
        if self.odom is not None:
            self.max_odom_gap = max(self.max_odom_gap, now - self.odom_received)
        self.odom = msg
        self.odom_received = now

    def on_command(self, msg):
        now = time.monotonic()
        if self.command is not None:
            self.max_command_gap = max(self.max_command_gap, now - self.command_received)
        self.command = msg
        self.command_received = now

    def on_offset(self, msg):
        self.offset = msg
        self.offset_received = time.monotonic()
        self.saw_line |= math.isfinite(msg)
        self.line_frames += 1
        self.detected_frames += int(math.isfinite(msg))

    def on_camera(self):
        now = time.monotonic()
        if self.first_camera is None:
            self.first_camera = now
        if self.last_camera is not None:
            self.max_camera_gap = max(self.max_camera_gap, now - self.last_camera)
        self.last_camera = now
        self.camera_frames += 1

    def on_state(self, state):
        if state == 'searching' and self.control_state != state:
            self.searches += 1
        self.control_state = state

    def sample(self):
        now = time.monotonic()
        elapsed = now - self.start
        fresh = all(now - received < 0.65 for received in (
            self.odom_received, self.command_received,
        ))
        if elapsed > VERIFICATION_TIMEOUT_S:
            self.finish(False, 'Timed out before verifying a stop beyond the final bends.')
            return
        if elapsed > 50 and not self.saw_line:
            self.finish(False, 'No track detection within 50 seconds. Check the camera, bridge and rendering logs.')
            return
        stamp_s, x, y, odom_linear, odom_angular = self.odom or (None,) * 5
        cmd_linear, cmd_angular = self.command or (None, None)
        error = None if x is None else distance_to_track(x, y, self.points)
        camera_age = None if self.last_camera is None else now - self.last_camera
        line_age = None if self.offset is None else now - self.offset_received
        line_found = line_age is not None and line_age <= FRAME_TIMEOUT_S and math.isfinite(self.offset)
        self.writer.writerow([
            round(elapsed, 3), stamp_s,
            x, y, error, self.offset if line_found else math.nan,
            cmd_linear, cmd_angular,
            odom_linear, odom_angular,
            self.control_state, None if camera_age is None else round(camera_age, 3),
            round(now - self.odom_received, 3) if self.odom is not None else None,
            round(now - self.command_received, 3) if self.command is not None else None,
            None if line_age is None else round(line_age, 3),
        ])
        self.csv_file.flush()
        if not fresh:
            self.stop_since = None
            return

        self.furthest_x = max(self.furthest_x, x)

        if self.saw_line and 0.15 < x < TURN_START_M:
            self.samples['straight'].append((error, line_found))
        if self.saw_line and TURN_START_M <= x <= TURN_END_M:
            self.samples['turns'].append((error, line_found))
            for bend, samples in zip(BENDS, self.bend_samples):
                if bend.start_m <= x < bend.end_m:
                    samples.append((error, line_found))
                    break

        stopped = (self.control_state in ('finished', 'line_not_found') and self.saw_line and
                   abs(cmd_linear) < 1e-9 and abs(cmd_angular) < 1e-9 and
                   abs(odom_linear) <= 0.015 and abs(odom_angular) <= 0.08)
        if not stopped:
            self.stop_since = None
            return
        if self.stop_since is None:
            self.stop_since = now
        if now - self.stop_since >= 1.0:
            reached_end = x >= LOSS_ZONE_M
            reason = ('Robot stopped in the finish zone after losing the line.' if reached_end else
                      'Robot lost the line and stopped before the finish zone.')
            self.finish(reached_end, reason)

    def tracking_check(self, samples, end_m):
        errors = [error for error, _ in samples]
        line_samples = sum(found for _, found in samples)
        rms = math.sqrt(sum(error ** 2 for error in errors) / len(errors)) if errors else None
        return {
            'passed': self.furthest_x >= end_m and line_samples >= MIN_SECTION_SAMPLES
            and rms is not None and rms <= MAX_RMS_ERROR_M,
            'samples': len(errors),
            'line_samples': line_samples,
            'rms_tracking_error_m': rms,
            'max_tracking_error_m': max(errors, default=None),
        }

    def finish(self, line_loss_passed, reason):
        checks = {
            'straight': self.tracking_check(self.samples['straight'], TURN_START_M),
            'turns': self.tracking_check(self.samples['turns'], TURN_END_M),
        }
        for number, (bend, errors) in enumerate(zip(BENDS, self.bend_samples), start=1):
            checks[f'bend_{number}'] = {
                'x_start_m': bend.start_m,
                'x_end_m': bend.end_m,
                **self.tracking_check(errors, bend.end_m),
            }
        checks['line_loss'] = {'passed': line_loss_passed}
        passed = all(check['passed'] for check in checks.values())
        self.result = {
            'status': 'passed' if passed else 'failed',
            'reason': reason,
            'furthest_x_m': self.furthest_x,
            'finish_zone_starts_at_m': LOSS_ZONE_M,
            'tracking_reference': 'wheel odometry versus the configured centerline',
            'camera': {
                'frames_received_by_verifier': self.camera_frames,
                'mean_rate_hz': (
                    (self.camera_frames - 1) / (self.last_camera - self.first_camera)
                    if self.camera_frames > 1 and self.last_camera > self.first_camera else None
                ),
                'longest_interval_s': self.max_camera_gap,
                'controller_frames': self.line_frames,
                'frames_with_line': self.detected_frames,
                'searches_started': self.searches,
            },
            'message_intervals_s': {
                'odometry_max': self.max_odom_gap,
                'command_max': self.max_command_gap,
            },
            'checks': checks,
        }
        pending = self.directory / 'result.json.tmp'
        pending.write_text(json.dumps(self.result, indent=2) + '\n', encoding='utf-8')
        pending.replace(self.directory / 'result.json')
        self.log_info(f'Verification {self.result["status"]}. {reason}')
