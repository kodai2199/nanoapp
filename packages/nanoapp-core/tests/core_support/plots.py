"""What the map-plot tests share."""


def grid_points(nx: int, ny: int, skip: set[tuple[int, int]] = frozenset()):
    """Map points x = column index, y = row index, serpentine order."""
    points = []
    for j in range(ny):
        for i in range(nx) if j % 2 == 0 else reversed(range(nx)):
            if (i, j) not in skip:
                points.append({"x": float(i), "y": float(j), "r": 1.0 + i + 2 * j})
    return points
