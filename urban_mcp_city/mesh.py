"""Bounded integer topology checks on caller-supplied or converted triangles."""
from collections import defaultdict
from math import hypot


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b))


def check(vertices, triangles):
    if not 3 <= len(vertices) <= 256 or not 1 <= len(triangles) <= 512:
        raise ValueError("Expect 3 to 256 vertices and 1 to 512 triangles")
    if any(len(v) != 3 or any(type(x) is not int or abs(x) > 10**9 for x in v) for v in vertices):
        raise ValueError("Vertices must be bounded integer millimetres")
    if len({tuple(v) for v in vertices}) != len(vertices):
        raise ValueError("Duplicate vertex coordinates")
    edges = defaultdict(list)
    used, seen = set(), set()
    signed = degenerate = 0
    surface = 0
    for idx, face in enumerate(triangles):
        if len(face) != 3 or any(type(i) is not int or not 0 <= i < len(vertices) for i in face):
            raise ValueError("Check zero-based triangle indices")
        key = tuple(sorted(face))
        if key in seen:
            raise ValueError("Duplicate triangle")
        seen.add(key)
        used.update(face)
        i, j, k = face
        a, b, c = (vertices[v] for v in face)
        normal = cross(subtract(b, a), subtract(c, a))
        if len(set(face)) != 3:
            raise ValueError("Repeated vertex index")
        degenerate += not any(normal)
        surface += hypot(*normal)
        signed += sum(x * y for x, y in zip(a, normal))
        for u, v in ((i, j), (j, k), (k, i)):
            edges[min(u, v), max(u, v)].append((idx, u < v))

    boundary = crowded = inconsistent = 0
    graph = defaultdict(set)
    for incident in edges.values():
        boundary += len(incident) == 1
        crowded += len(incident) > 2
        inconsistent += len(incident) == 2 and incident[0][1] == incident[1][1]
        first = incident[0][0]
        for other, _ in incident[1:]:
            graph[first].add(other)
            graph[other].add(first)
    reached = set()
    stack = [0]
    while stack:
        index = stack.pop()
        if index not in reached:
            reached.add(index)
            stack.extend(graph[index] - reached)
    connected = len(reached) == len(triangles)
    passes = connected and not (boundary or crowded or inconsistent or degenerate) and signed > 0
    return dict(vertices=len(vertices), unused=len(vertices) - len(used), triangles=len(triangles),
                open_edges=boundary, nonmanifold_edges=crowded, inconsistent_edges=inconsistent,
                connected=connected, degenerate_triangles=degenerate,
                passes_screen=passes, triangle_area_m2=round(surface / 2e6, 6),
                volume_m3=round(signed / 6e9, 6) if passes else None,
                limit="Edge and orientation screen only. No self-intersection or survey check.")
