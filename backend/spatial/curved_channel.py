"""Bounded parametric passage, tessellated in the component's local frame."""
from __future__ import annotations

import math


def build_channel(*, bore, start_width, end_width, height, wall, turn, segments):
    """Sweep a rectangular hollow section around Y, growing its radial width.

    Both ends are open; the rims join the inner and outer wall surfaces. The
    geometry describes a passage, with no claim about the flow through it.
    Scalar ranges and segment budget are enforced by the skill registry.
    """
    if 2 * wall >= min(start_width, end_width, height):
        raise ValueError('wall consumes the curved channel cavity')
    vertices = []
    ports = []
    half = height / 2
    for i in range(segments + 1):
        fraction = i / segments
        angle = math.radians(turn * fraction)
        x, z = math.cos(angle), math.sin(angle)
        width = start_width + (end_width - start_width) * fraction
        outer = bore + width
        section = [(bore, -half), (outer, -half), (outer, half), (bore, half)]
        section += [(bore + wall, -half + wall), (outer - wall, -half + wall),
                    (outer - wall, half - wall), (bore + wall, half - wall)]
        vertices.extend([r * x, y, r * z] for r, y in section)
        if i in (0, segments):
            center = bore + width / 2
            ports.append([center * x, 0, center * z])

    faces = []

    def quad(a, b, c, d):
        faces.extend(([a, b, c], [a, c, d]))

    for i in range(segments):
        start = i * 8
        for j in range(4):
            a, b = start + j, start + (j + 1) % 4
            quad(a, b, b + 8, a + 8)
            quad(b + 4, a + 4, a + 12, b + 12)
    for j in range(4):
        a, b = j, (j + 1) % 4
        quad(b, a, a + 4, b + 4)
        end = segments * 8
        quad(end + a, end + b, end + b + 4, end + a + 4)

    size = [max(v[i] for v in vertices) - min(v[i] for v in vertices) for i in range(3)]
    return {'op': 'mesh', 'vertices': vertices, 'faces': faces, 'fit': 'none'}, size, dict(zip(('start_port', 'end_port'), ports))
