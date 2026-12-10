"""Extract a continuous dark stripe from downward-facing camera rows."""

from typing import NamedTuple


ENCODING_CHANNELS = {'mono8': 1, 'rgb8': 3, 'bgr8': 3, 'rgba8': 4, 'bgra8': 4}
FRAME_TIMEOUT_S = 0.45


class LineObservation(NamedTuple):
    offset: float
    at_edge: bool


def _row_runs(row, width, channels):
    """Return the centres of plausible dark runs on a bright background."""
    if channels == 1:
        intensity = row
    else:
        intensity = [max(rgb) for rgb in zip(row[::channels], row[1::channels], row[2::channels])]
    if sum(level >= 135 for level in intensity) < width * 0.35:
        return []

    runs = []
    start = None
    for column, level in enumerate([*intensity, 255]):
        if level < 105:
            if start is None:
                start = column
            continue
        if start is not None:
            size = column - start
            clipped = start == 0 or column == width
            minimum = 2 if clipped else max(3, int(width * 0.022))
            if minimum <= size <= width * 0.45:
                midpoint = (start + column - 1) / 2
                if clipped:
                    midpoint = 0 if start == 0 else width - 1
                runs.append((2 * midpoint / (width - 1) - 1, clipped))
            start = None
    return runs


def observe_line(data, width, height, step, encoding):
    """Return a normalized steering observation, with positive values to the right."""
    channels = ENCODING_CHANNELS.get(encoding)
    if (channels is None or width < 24 or height < 24 or
            step < width * channels or len(data) < step * height):
        return None

    # Build continuous candidates from bottom to top, allowing one obscured row.
    # A horizontal finish edge or an isolated dark speck has too little support.
    raw = memoryview(data).cast('B')
    paths = []
    for index in range(10):
        fraction = 0.94 - index * 0.067
        start = int(height * fraction) * step
        row = raw[start:start + width * channels]
        previous = [path for path in paths if index - path[-1][0] <= 2]
        for offset, clipped in _row_runs(row, width, channels):
            matching = [
                path for path in previous
                if abs(offset - path[-1][2]) <= 0.26 * (index - path[-1][0])
            ]
            best = max(matching, key=lambda path: (len(path), -abs(offset - path[-1][2])), default=[])
            paths.append([*best, (index, fraction, offset, clipped)])

    path = max(paths, key=lambda points: (len(points), -points[0][0], -abs(points[0][2])), default=[])
    if len(path) < 3:
        return None
    weights = [1 / (0.12 + abs(fraction - 0.70)) for _, fraction, _, _ in path]
    offset = sum(point[2] * weight for point, weight in zip(path, weights)) / sum(weights)
    return LineObservation(offset, sum(point[3] for point in path) >= len(path) / 2)


def line_offset(data, width, height, step, encoding):
    """Supply the scalar offset to existing consumers of camera observations."""
    observation = observe_line(data, width, height, step, encoding)
    return observation.offset if observation is not None else None
