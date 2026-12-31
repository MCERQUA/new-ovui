"""Generate Watch card coordinates without changing the live graph."""
from collections import defaultdict
import math

# Full-size card plus the gap used by Watch.
DX, DY = 190 + 12, 64 + 12
VIEWS = ("tidy", "flow")


def valid_position(p):
    return (isinstance(p, dict) and set(p) == {"x", "y"}
            and all(type(v) in (float, int) and abs(v) <= 1_000_000 for v in p.values()))


def _layers(nodes, edges):
    """Upstream cards go first. Keep parallel jobs near their shared source."""
    parents = defaultdict(list)
    for edge in edges:
        parents[edge["to"]].append(edge["from"])
    remaining = {n["id"] for n in nodes}
    layers = []
    while remaining:
        ready = [i for i in remaining if remaining.isdisjoint(parents[i])]
        # A cyclic group still has to be visible.
        if not ready:
            ready = list(remaining)
        layers.append(sorted(ready, key=lambda i: (parents[i], i)))
        remaining.difference_update(ready)
    return layers


def generate(view, graph, mine):
    """Tidy follows the spatial order in Mine. Flow follows the wires."""
    labels = {z["id"]: z["label"].split(" — ")[0] for z in graph["zones"]}
    groups = defaultdict(list)
    places = {}
    for n in graph["nodes"]:
        groups[n["zone"]].append(n)
        pos = mine.get(n["id"])
        places[n["id"]] = pos if valid_position(pos) else n

    def center(zone):
        return sum(places[n["id"]]["x"] for n in groups[zone]) / len(groups[zone])

    zones = list(labels)
    if view == "tidy":
        zones = sorted(groups, key=center)
    positions, titles = {}, []
    x = 0
    for zone in zones:
        nodes = groups[zone]
        if not nodes:
            continue
        text = labels[zone]
        # Allow for the status badge drawn after the title.
        minimum = math.ceil((len(text) * 40 * .67 + 170) / DX)
        if view == "tidy":
            cols = max(minimum, math.ceil(math.sqrt(len(nodes))))
            ids = sorted((n["id"] for n in nodes),
                         key=lambda i: (places[i]["y"], places[i]["x"], i))
            for start in range(0, len(ids), cols):
                row = sorted(ids[start:start + cols], key=lambda i: places[i]["x"])
                for col, i in enumerate(row):
                    positions[i] = {"x": x + col * DX, "y": (1 + start // cols) * DY}
        else:
            layers = _layers(nodes, graph["edges"])
            # Wrap broad layers such as helpers without splitting a chain.
            height = max(1, math.ceil(math.sqrt(len(nodes) * DX / DY)))
            cols = 0
            for layer in layers:
                for j, i in enumerate(layer):
                    positions[i] = {"x": x + (cols + j // height) * DX, "y": (1 + j % height) * DY}
                cols += math.ceil(len(layer) / height)
        width = max(cols, minimum) * DX - 12
        titles.append({"id": zone, "text": text, "ids": [n["id"] for n in nodes],
                       "x": x, "y": 0, "w": width, "h": 64, "min": minimum})
        x += width + 44
    return {"positions": positions, "titles": titles}


def add_cards(made, graph, ids):
    """Fill free slots under existing headings. Regenerate on removal or a new zone."""
    positions = made["positions"]
    if not positions.keys() < ids:
        return False
    titles = {t["id"]: t for t in made["titles"]}
    for node in graph["nodes"]:
        if node["id"] in positions:
            continue
        title = titles.get(node["zone"])
        if not title:
            return False
        slots = []
        for col in range((title["w"] + 12) // DX):
            x = title["x"] + col * DX
            y = title["y"] + DY
            # A dragged card can occupy parts of two rows or columns.
            for top in sorted(p["y"] for p in positions.values() if abs(p["x"] - x) < DX):
                if top >= y + DY:
                    break
                if top > y - DY:
                    y += DY * math.ceil((top + DY - y) / DY)
            slots.append((y, x))
        y, x = min(slots)
        positions[node["id"]] = {"x": x, "y": y}
        title["ids"].append(node["id"])
    return True
