"""Enumerate lamp-head sections on an integer-mm grid; emit JSON and optional SVG."""
import argparse
import json
from fractions import Fraction
from pathlib import Path


def interval(values):
    lo, hi = values
    if type(lo) is not int or type(hi) is not int or not 0 < lo <= hi:
        raise ValueError("Bounds must be ordered positive integer millimetres")
    return range(lo, hi + 1)


def solve(spec):
    radius, stack, clearance = (
        spec[key] for key in ("aperture_radius_mm", "fixed_stack_mm", "clearance_mm")
    )
    heights = interval(spec["diffuser_height_bounds_mm"])
    recesses = interval(spec["recess_bounds_mm"])
    eyes = spec["eyes_distance_height_mm"]
    if any(type(value) is not int or value <= 0 for value in (radius, stack, clearance)):
        raise ValueError("Radius, fixed stack and clearance must be positive integers")
    if not eyes or any(
        type(distance) is not int or type(height) is not int or distance <= radius or height < 0
        for distance, height in eyes
    ):
        raise ValueError("Specify integer eye positions outside the aperture")
    if len(heights) * len(recesses) > 100000:
        raise ValueError("Grid exceeds 100000 candidates")

    feasible = []
    for height in reversed(heights):
        # Conservative maximum fall between any diffuser point and the aperture rim.
        required = clearance + max(
            Fraction(max(0, height - eye_height) * 2 * radius, distance - radius)
            for distance, eye_height in eyes
        )
        for recess in recesses:
            if recess >= required:
                feasible.append((height, recess, Fraction(recess) - required))
                break

    front = []
    for height, recess, reserve in feasible:
        if not front or recess < front[-1]["recess_mm"]:
            front.append({
                "id": f"h{height}-d{recess}",
                "diffuser_height_mm": height,
                "recess_mm": recess,
                "head_thickness_mm": stack + recess,
                "reserve_after_clearance_mm": round(float(reserve), 6),
            })
    return {
        "status": "FEASIBLE_ON_GRID" if front else "NO_FEASIBLE_ON_GRID",
        "grid_points": len(heights) * len(recesses),
        "objectives": ["maximize diffuser height", "minimize head thickness"],
        "pareto": front,
    }


def svg(spec, front):
    radius = spec["aperture_radius_mm"]
    stack = spec["fixed_stack_mm"]
    # Three positions on the front share the same coordinate scale.
    indices = sorted({0, len(front) // 2, len(front) - 1}) if front else []
    width = max(1, len(indices)) * 230
    scale = min(Fraction(80, radius), Fraction(120, stack + spec["recess_bounds_mm"][1]))
    scale = float(scale)
    panel = []
    for column, index in enumerate(indices):
        row = front[index]
        center = 115 + 230 * column
        half = radius * scale
        y = 150
        top = y - stack * scale
        bottom = y + row["recess_mm"] * scale
        panel.extend([
            f'<path d="M {center-half} {bottom} V {top} H {center+half} V {bottom}" '
            'fill="none" stroke="#203548" stroke-width="4"/>',
            f'<path d="M {center-half} {y} H {center+half}" stroke="#007b83" stroke-width="3"/>',
            f'<text x="{center}" y="295">h {row["diffuser_height_mm"]} mm / d {row["recess_mm"]} mm</text>',
        ])
    if not panel:
        panel.append('<text x="115" y="150">No feasible section</text>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 320" role="img">'
        '<title>Lamp head sections, aligned at the diffuser</title>'
        f'<rect width="{width}" height="320" fill="#f4f7fa"/>'
        '<g text-anchor="middle" fill="#203548" font-family="sans-serif" font-size="14">'
        + "".join(panel) + "</g></svg>\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--svg", type=Path)
    args = parser.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        result = solve(spec)
        if args.svg:
            args.svg.write_text(svg(spec, result["pareto"]), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Invalid input or output: {error}\n")
    print(json.dumps(result, indent=2))
    return 0 if result["pareto"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
