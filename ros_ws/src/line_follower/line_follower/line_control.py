"""Camera steering, bounded line reacquisition, and independent stop conditions."""

import math

from .vision import FRAME_TIMEOUT_S


DEFAULT_SPEED = 0.125
DEFAULT_KP = 1.20
DEFAULT_KI = 0.08
DEFAULT_KD = 0.18
DEFAULT_MAX_YAW = 0.62
SEARCH_RATE = 0.48
SWEEP_LEG_S = 1.90


def clamp(value, limit):
    return max(-limit, min(limit, value))


class LineControl:
    def __init__(self, *, speed=DEFAULT_SPEED, kp=DEFAULT_KP, ki=DEFAULT_KI,
                 kd=DEFAULT_KD, max_yaw=DEFAULT_MAX_YAW):
        if (not all(math.isfinite(value) for value in (speed, kp, ki, kd, max_yaw)) or
                min(speed, kp, max_yaw) <= 0 or min(ki, kd) < 0):
            raise ValueError('Use positive speed, Kp and yaw limit, and nonnegative Ki and Kd')
        self.speed, self.kp, self.ki, self.kd, self.max_yaw = speed, kp, ki, kd, max_yaw
        self.state = 'waiting_for_camera'
        self.last_frame = -math.inf
        self.last_pid_frame = None
        self.last_offset = 0.0
        self.search_direction = 1.0
        self.search_started = None
        self.visible_frames = self.blank_frames = 0
        self.has_tracked = False
        self.error = self.integral = self.derivative = self.steering = 0.0
        self.target = (0.0, 0.0)

    def _stop(self, state):
        self.last_pid_frame = None
        self.integral = self.derivative = self.steering = 0.0
        self.state = state
        self.target = (0.0, 0.0)

    def observe(self, line, now, *, at_finish=False):
        if self.state == 'finished':
            return
        if now - self.last_frame > FRAME_TIMEOUT_S:
            self.visible_frames = self.blank_frames = 0
            self.search_started = None
            self._stop('waiting_for_camera')
        self.last_frame = now
        if line is None:
            self.visible_frames = 0
            self.blank_frames += 1
            if self.has_tracked and at_finish:
                if self.blank_frames >= 2:
                    self._stop('finished')
                else:
                    self._stop('confirming_finish')
                return
            self._search(now)
            return

        # Require consecutive images after a loss or a stream interruption.
        self.visible_frames += 1
        self.blank_frames = 0
        if self.visible_frames < 2:
            self._stop('acquiring_line')
            return
        self.search_started = None
        self.has_tracked = True
        self._track(line, now)

    def _track(self, line, now):
        if self.last_pid_frame is None:
            dt = 0.05
            self.error = line.offset
        else:
            dt = min(0.25, max(0.02, now - self.last_pid_frame))
        self.last_pid_frame = now
        previous = self.error
        self.error += dt / (0.07 + dt) * (line.offset - self.error)
        rate = (self.error - previous) / dt
        self.derivative += dt / (0.11 + dt) * (rate - self.derivative)
        proportional_derivative = self.kp * self.error + self.kd * self.derivative
        integral = clamp(self.integral + self.error * dt, 0.30)
        candidate = proportional_derivative + self.ki * integral
        if not line.at_edge and (abs(candidate) <= self.max_yaw or candidate * self.error < 0):
            self.integral = integral
        target_yaw = clamp(-(proportional_derivative + self.ki * self.integral), self.max_yaw)
        self.steering += clamp(target_yaw - self.steering, 1.8 * dt)

        severity = max(abs(self.error), 0.75 * abs(self.steering) / self.max_yaw)
        linear = self.speed * (1.0 - 0.72 * min(1.0, severity))
        if line.at_edge:
            linear = min(0.025, linear)
        if abs(line.offset) >= 0.72:
            linear = 0.0
        if abs(line.offset) >= 0.07:
            self.last_offset = line.offset
        self.state = 'tracking'
        self.target = (linear, self.steering)

    def _search(self, now):
        if not self.has_tracked or self.blank_frames < 2:
            self._stop('waiting_for_line')
            return
        if self.search_started is None:
            self._stop('searching')
            self.search_started = now
            self.search_direction = -1.0 if self.last_offset > 0 else 1.0
        elapsed = now - self.search_started
        if elapsed >= 4 * SWEEP_LEG_S:
            self._stop('line_not_found')
            return
        direction = (
            -self.search_direction if SWEEP_LEG_S <= elapsed < 3 * SWEEP_LEG_S else self.search_direction
        )
        self.state = 'searching'
        self.target = (0.0, min(SEARCH_RATE, self.max_yaw) * direction)

    def command(self, now):
        if self.state != 'finished' and now - self.last_frame > FRAME_TIMEOUT_S:
            self._stop('waiting_for_camera')
        return self.target
