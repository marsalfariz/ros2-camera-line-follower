"""Exercise the production controller using projected floor pixels."""

import json
import math
from pathlib import Path
import sys
from typing import NamedTuple
from xml.etree import ElementTree

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ros_ws/src/line_follower'))

from line_follower import track
from line_follower.line_control import LineControl
from line_follower.vision import FRAME_TIMEOUT_S, observe_line


WORLD = ElementTree.parse(ROOT / 'ros_ws/src/line_follower/worlds/track.sdf.in')
ROBOT = WORLD.find(".//model[@name='line_robot']")
CHASSIS = ROBOT.find("./link[@name='chassis']")
SENSOR = CHASSIS.find("./sensor[@name='line_camera']")
WIDTH = int(SENSOR.findtext('camera/image/width'))
HEIGHT = int(SENSOR.findtext('camera/image/height'))
DT = 0.05
CAMERA_X, CAMERA_Y, CAMERA_Z, _, PITCH, _ = map(float, SENSOR.findtext('pose').split())
HEIGHT_M = CAMERA_Z + sum(float(link.findtext('pose').split()[2]) for link in (ROBOT, CHASSIS))
FOCAL = WIDTH / (2 * math.tan(float(SENSOR.findtext('camera/horizontal_fov')) / 2))
U, V = np.meshgrid((np.arange(WIDTH) - (WIDTH - 1) / 2) / FOCAL,
                   (np.arange(HEIGHT) - (HEIGHT - 1) / 2) / FOCAL)
RAY_Z = -np.sin(PITCH) - V * np.cos(PITCH)
FLOOR_X = CAMERA_X - (np.cos(PITCH) - V * np.sin(PITCH)) * HEIGHT_M / RAY_Z
FLOOR_Y = CAMERA_Y + U * HEIGHT_M / RAY_Z
CENTERLINE = np.array(track.centerline())
SEGMENTS = np.diff(CENTERLINE, axis=0)
SEGMENT_LENGTH_2 = (SEGMENTS ** 2).sum(axis=1)
BLANK = bytes([219]) * (WIDTH * HEIGHT)


class Scenario(NamedTuple):
    name: str
    y: float = 0.0
    yaw: float = 0.0
    frame_stride: int = 1
    blank_s: float = 0.0
    outage_s: float = 0.0
    yaw_bias: float = 0.0


def tracking_error(x, y):
    relative = np.array((x, y)) - CENTERLINE[:-1]
    along = (relative * SEGMENTS).sum(axis=1) / SEGMENT_LENGTH_2
    displacement = relative - np.clip(along, 0, 1)[:, None] * SEGMENTS
    return float(np.linalg.norm(displacement, axis=1).min())


def pixels(x, y, yaw):
    cosine, sine = math.cos(yaw), math.sin(yaw)
    px = x + cosine * FLOOR_X - sine * FLOOR_Y
    py = y + sine * FLOOR_X + cosine * FLOOR_Y
    center = np.zeros(px.shape)
    slope = np.zeros(px.shape)
    for bend in track.BENDS:
        mask = (px > bend.start_m) & (px < bend.end_m)
        period = 2 * np.pi / (bend.end_m - bend.start_m)
        phase = (px[mask] - bend.start_m) * period
        center[mask] = 0.5 * bend.excursion_m * (1 - np.cos(phase))
        slope[mask] = 0.5 * bend.excursion_m * period * np.sin(phase)
    stripe = (px >= -0.35) & (px <= track.FINISH_M)
    stripe &= np.abs(py - center) <= track.TRACK_WIDTH_M / 2 * np.hypot(1, slope)
    return np.where(stripe, 25, 219).astype(np.uint8).tobytes()


def run(scenario):
    control = LineControl()
    x, y, yaw = 0.0, scenario.y, scenario.yaw
    sections = [[] for _ in track.BENDS]
    frames = found = searches = reacquisitions = stale_stops = 0
    previous_state = None
    blank_end = outage_end = None

    for index in range(5400):
        now = index * DT
        if x >= 3.0 and scenario.blank_s and blank_end is None:
            blank_end = now + scenario.blank_s
        if x >= 8.7 and scenario.outage_s and outage_end is None:
            outage_end = now + scenario.outage_s
        if (outage_end is None or now >= outage_end) and index % scenario.frame_stride == 0:
            frame = BLANK if blank_end is not None and now < blank_end else pixels(x, y, yaw)
            line = observe_line(frame, WIDTH, HEIGHT, WIDTH, 'mono8')
            frames += 1
            found += line is not None
            control.observe(line, now, at_finish=x >= track.LOSS_ZONE_M and abs(y) < 0.30)

        speed, yaw_rate = control.command(now)
        if previous_state != control.state:
            searches += control.state == 'searching'
            stale_stops += control.state == 'waiting_for_camera' and now > 0
            reacquisitions += control.state == 'tracking' and (
                searches > reacquisitions
            )
        previous_state = control.state
        if control.state == 'searching':
            assert speed == 0.0 and abs(yaw_rate) <= 0.48
        if now - control.last_frame > FRAME_TIMEOUT_S:
            assert (speed, yaw_rate) == (0.0, 0.0)

        for bend, section in zip(track.BENDS, sections):
            if bend.start_m <= x < bend.end_m:
                section.append(tracking_error(x, y))
                break
        if control.state == 'finished':
            break
        actual_yaw_rate = yaw_rate + (scenario.yaw_bias if speed else 0.0)
        yaw_mid = yaw + actual_yaw_rate * DT / 2
        x += speed * math.cos(yaw_mid) * DT
        y += speed * math.sin(yaw_mid) * DT
        yaw += actual_yaw_rate * DT

    assert control.state == 'finished' and (speed, yaw_rate) == (0.0, 0.0), (scenario, x, y, yaw)
    assert x >= track.LOSS_ZONE_M and all(sections), (scenario, x)
    rms = [math.sqrt(sum(error ** 2 for error in section) / len(section)) for section in sections]
    assert max(rms) <= 0.12, (scenario, rms)
    if scenario.blank_s:
        assert searches >= 1 and reacquisitions >= 1, scenario
    if scenario.outage_s:
        assert stale_stops >= 1, scenario
    return {
        'scenario': scenario.name,
        'start_y_m': scenario.y,
        'start_yaw_rad': scenario.yaw,
        'stop_x_m': round(x, 4),
        'model_time_s': round(now, 2),
        'bend_rms_m': [round(error, 5) for error in rms],
        'max_bend_error_m': round(max(max(section) for section in sections), 5),
        'line_frames': found,
        'camera_frames': frames,
        'searches': searches,
        'reacquisitions': reacquisitions,
        'stale_frame_stops': stale_stops,
        'status': 'passed',
    }


def main():
    cases = [
        Scenario('centered'),
        Scenario('offset_left', 0.10, 0.12),
        Scenario('offset_right', -0.10, -0.12),
        Scenario('blank_frames_in_bend', blank_s=0.85),
        Scenario('stale_stream_in_bend', outage_s=1.2),
        Scenario('slower_camera_and_yaw_bias', frame_stride=4, yaw_bias=0.06),
    ]
    results = [run(case) for case in cases]
    report = {
        'method': 'Pinhole projection and ideal differential-drive kinematics with the production '
                  'camera detector and PID. Includes injected faults. No live Gazebo data.',
        'cases': results,
    }
    payload = json.dumps(report, indent=2) + '\n'
    print(payload, end='')
    output = ROOT / 'validation'
    output.mkdir(exist_ok=True)
    (output / 'offline-camera-model.json').write_text(payload, encoding='utf-8')


if __name__ == '__main__':
    main()
