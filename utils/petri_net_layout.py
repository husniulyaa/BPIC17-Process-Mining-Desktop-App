"""Sugiyama bipartite hierarchical layout engine for PM4Py Petri nets.

Converts any PM4Py ``PetriNet`` together with its ``initial_marking`` and
``final_marking`` into deterministic 2D coordinates suitable for interactive
rendering in ``QGraphicsScene`` (without requiring an external Graphviz
``dot`` binary).

Supports:
- Places (regular, initial marking with tokens, final marking double-circle)
- Visible transitions (labeled activity boxes)
- Silent / invisible transitions (tau bars where ``transition.label is None``)
- Directed arcs (including arc weights > 1, cycles/back-edges, and bidirectional
  loops)
- Disconnected components (common in Alpha Miner on real logs like Sepsis)
- Both Left-to-Right (``"LR"``) and Top-to-Bottom (``"TB"``) orientations
"""

from __future__ import annotations

from collections import deque
from typing import Any

PLACE_DIAMETER = 44.0
TRANSITION_HEIGHT = 44.0
SILENT_THICKNESS = 16.0
SILENT_LENGTH = 44.0


def _marking_counts(marking: Any) -> dict[Any, int]:
    """Extract {place_obj: positive_int_tokens} safely from a PM4Py Marking or dict."""
    if not marking:
        return {}
    counts: dict[Any, int] = {}
    items = marking.items() if hasattr(marking, "items") else []
    for place, tokens in items:
        try:
            tok = int(tokens)
        except (TypeError, ValueError):
            tok = 1
        if tok > 0:
            counts[place] = tok
    return counts


def _format_marking_text(
    marking_counts: dict[Any, int],
    obj_to_name: dict[int, str],
) -> tuple[list[str], str]:
    if not marking_counts:
        return [], "{}"
    entries: list[tuple[str, int]] = []
    for place, tok in marking_counts.items():
        pname = obj_to_name.get(id(place), str(getattr(place, "name", place)))
        entries.append((pname, tok))
    entries.sort(key=lambda item: item[0])
    names = [name for name, _ in entries]
    formatted = "{" + ", ".join(f"{name}: {tok}" for name, tok in entries) + "}"
    return names, formatted


def _transition_dimensions(label: str | None, orientation: str) -> tuple[float, float]:
    if label is None or not str(label).strip():
        if orientation == "TB":
            return SILENT_LENGTH, SILENT_THICKNESS
        return SILENT_THICKNESS, SILENT_LENGTH

    clean = str(label).strip()
    if len(clean) <= 18:
        width = max(116.0, len(clean) * 7.6 + 26.0)
        height = TRANSITION_HEIGHT
    elif len(clean) <= 34:
        width = min(196.0, max(148.0, (len(clean) / 1.7) * 7.4 + 28.0))
        height = 50.0
    else:
        width = 208.0
        height = 56.0
    return float(width), float(height)


def compute_petri_net_layout(
    net: Any,
    initial_marking: Any = None,
    final_marking: Any = None,
    *,
    orientation: str = "LR",
) -> dict[str, Any]:
    """Compute a clean layered layout for a PM4Py Petri net.

    Parameters
    ----------
    net:
        A PM4Py ``PetriNet`` instance (or duck-typed object exposing
        ``.places``, ``.transitions``, and ``.arcs``).
    initial_marking:
        Optional PM4Py ``Marking`` (or ``dict[Place, int]``).
    final_marking:
        Optional PM4Py ``Marking`` (or ``dict[Place, int]``).
    orientation:
        ``"LR"`` (Left-to-Right, standard Petri net direction) or
        ``"TB"`` (Top-to-Bottom).

    Returns
    -------
    dict
        ``{"nodes": dict[id, node_dict], "edges": list[edge_dict], "stats": dict}``.
    """
    orient = "TB" if str(orientation).upper() == "TB" else "LR"
    if net is None:
        return {
            "nodes": {},
            "edges": [],
            "stats": {
                "place_count": 0,
                "transition_count": 0,
                "visible_transition_count": 0,
                "silent_transition_count": 0,
                "arc_count": 0,
                "initial_marking_places": [],
                "final_marking_places": [],
                "initial_marking_text": "{}",
                "final_marking_text": "{}",
                "orientation": orient,
            },
        }

    raw_places = sorted(
        list(getattr(net, "places", []) or []),
        key=lambda p: str(getattr(p, "name", "")),
    )
    raw_transitions = sorted(
        list(getattr(net, "transitions", []) or []),
        key=lambda t: (
            str(getattr(t, "label", "") or ""),
            str(getattr(t, "name", "")),
        ),
    )
    raw_arcs = list(getattr(net, "arcs", []) or [])

    im_counts = _marking_counts(initial_marking)
    fm_counts = _marking_counts(final_marking)
    im_by_id = {id(p): tok for p, tok in im_counts.items()}
    fm_by_id = {id(p): tok for p, tok in fm_counts.items()}
    im_by_name = {
        str(getattr(p, "name", p)): tok for p, tok in im_counts.items()
    }
    fm_by_name = {
        str(getattr(p, "name", p)): tok for p, tok in fm_counts.items()
    }

    obj_to_id: dict[int, str] = {}
    obj_to_name: dict[int, str] = {}
    nodes: dict[str, dict[str, Any]] = {}

    for idx, p in enumerate(raw_places):
        pname = str(getattr(p, "name", f"p_{idx}"))
        nid = f"P:{idx}:{pname}"
        obj_to_id[id(p)] = nid
        obj_to_name[id(p)] = pname
        init_tok = im_by_id.get(id(p), im_by_name.get(pname, 0))
        fin_tok = fm_by_id.get(id(p), fm_by_name.get(pname, 0))
        nodes[nid] = {
            "id": nid,
            "kind": "place",
            "name": pname,
            "label": pname,
            "is_silent": False,
            "is_initial": init_tok > 0,
            "initial_tokens": int(init_tok),
            "is_final": fin_tok > 0,
            "final_tokens": int(fin_tok),
            "in_degree": 0,
            "out_degree": 0,
            "layer": 0,
            "x": 0.0,
            "y": 0.0,
            "width": PLACE_DIAMETER,
            "height": PLACE_DIAMETER,
        }

    visible_t_count = 0
    silent_t_count = 0
    for idx, t in enumerate(raw_transitions):
        tname = str(getattr(t, "name", f"t_{idx}"))
        raw_label = getattr(t, "label", None)
        label_str = None if raw_label is None or not str(raw_label).strip() else str(raw_label).strip()
        is_silent = label_str is None
        if is_silent:
            silent_t_count += 1
        else:
            visible_t_count += 1
        nid = f"T:{idx}:{tname}"
        obj_to_id[id(t)] = nid
        obj_to_name[id(t)] = label_str or tname
        w, h = _transition_dimensions(label_str, orient)
        nodes[nid] = {
            "id": nid,
            "kind": "transition",
            "name": tname,
            "label": label_str,
            "is_silent": is_silent,
            "is_initial": False,
            "initial_tokens": 0,
            "is_final": False,
            "final_tokens": 0,
            "in_degree": 0,
            "out_degree": 0,
            "layer": 0,
            "x": 0.0,
            "y": 0.0,
            "width": w,
            "height": h,
        }

    # Extract arcs safely
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    rev_adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    edge_pairs: set[tuple[str, str]] = set()
    raw_edge_records: list[tuple[str, str, int]] = []

    for arc in raw_arcs:
        src_obj = getattr(arc, "source", None)
        dst_obj = getattr(arc, "target", None)
        src_id = obj_to_id.get(id(src_obj))
        dst_id = obj_to_id.get(id(dst_obj))
        if src_id is None or dst_id is None:
            continue
        try:
            weight = max(1, int(getattr(arc, "weight", 1) or 1))
        except (TypeError, ValueError):
            weight = 1
        raw_edge_records.append((src_id, dst_id, weight))
        edge_pairs.add((src_id, dst_id))
        adj[src_id].append(dst_id)
        rev_adj[dst_id].append(src_id)
        nodes[src_id]["out_degree"] += 1
        nodes[dst_id]["in_degree"] += 1

    # Deterministic adjacency ordering
    for nid in nodes:
        adj[nid].sort()
        rev_adj[nid].sort()

    im_names, im_text = _format_marking_text(im_counts, obj_to_name)
    fm_names, fm_text = _format_marking_text(fm_counts, obj_to_name)

    if not nodes:
        return {
            "nodes": {},
            "edges": [],
            "stats": {
                "place_count": 0,
                "transition_count": 0,
                "visible_transition_count": 0,
                "silent_transition_count": 0,
                "arc_count": 0,
                "initial_marking_places": im_names,
                "final_marking_places": fm_names,
                "initial_marking_text": im_text,
                "final_marking_text": fm_text,
                "orientation": orient,
            },
        }

    # ----------------------------------------------------- 1. LAYER ASSIGNMENT
    # Seed BFS from initial marking places (fallback: zero in-degree nodes)
    initial_ids = [nid for nid, info in nodes.items() if info["is_initial"]]
    if not initial_ids:
        initial_ids = [nid for nid, info in nodes.items() if info["in_degree"] == 0]
    if not initial_ids:
        initial_ids = [sorted(nodes.keys())[0]]

    final_ids = {nid for nid, info in nodes.items() if info["is_final"]}

    bfs_dist: dict[str, int] = {}
    queue: deque[str] = deque()
    for sid in sorted(initial_ids):
        bfs_dist[sid] = 0
        queue.append(sid)

    while queue:
        u = queue.popleft()
        for v in adj[u]:
            if v not in bfs_dist:
                bfs_dist[v] = bfs_dist[u] + 1
                queue.append(v)

    # Connected (reachable from start) vs disconnected nodes (e.g. Alpha Miner islands)
    main_nodes = [nid for nid in nodes if nid in bfs_dist]
    isolated_nodes = [nid for nid in sorted(nodes) if nid not in bfs_dist]

    # Longest-path relaxation along strictly forward BFS edges for main component
    ranks: dict[str, int] = {nid: bfs_dist[nid] for nid in main_nodes}
    main_sorted = sorted(main_nodes, key=lambda nid: (bfs_dist[nid], nid))
    for _ in range(3):
        changed = False
        for u in main_sorted:
            for v in adj[u]:
                if v in bfs_dist and bfs_dist[u] < bfs_dist[v]:
                    if ranks[v] < ranks[u] + 1:
                        ranks[v] = ranks[u] + 1
                        changed = True
        if not changed:
            break

    # Anchor pure sink final-marking places on the last layer
    max_main_rank = max(ranks.values(), default=0)
    for fid in final_ids:
        if fid in ranks and nodes[fid]["out_degree"] == 0:
            ranks[fid] = max(max_main_rank, ranks[fid])

    # Layer disconnected components locally starting at layer 0
    iso_ranks: dict[str, int] = {}
    if isolated_nodes:
        iso_set = set(isolated_nodes)
        iso_seeds = [
            nid
            for nid in isolated_nodes
            if not any(p in iso_set for p in rev_adj[nid])
        ]
        if not iso_seeds:
            iso_seeds = [isolated_nodes[0]]
        iq: deque[str] = deque()
        for sid in iso_seeds:
            iso_ranks[sid] = 0
            iq.append(sid)
        while iq:
            u = iq.popleft()
            for v in adj[u]:
                if v in iso_set and v not in iso_ranks:
                    iso_ranks[v] = iso_ranks[u] + 1
                    iq.append(v)
        for nid in isolated_nodes:
            if nid not in iso_ranks:
                iso_ranks[nid] = 0

    for nid, r in ranks.items():
        nodes[nid]["layer"] = r
    for nid, r in iso_ranks.items():
        nodes[nid]["layer"] = r

    # --------------------------------------------- 2. CROSSING MINIMIZATION
    def _layout_component(
        comp_nodes: list[str],
        comp_ranks: dict[str, int],
    ) -> dict[str, tuple[float, float]]:
        if not comp_nodes:
            return {}
        comp_set = set(comp_nodes)
        used_r = sorted(set(comp_ranks.values()))
        remap = {old_r: new_r for new_r, old_r in enumerate(used_r)}
        layers: list[list[str]] = [[] for _ in range(len(used_r))]
        for nid in sorted(comp_nodes):
            r = remap[comp_ranks[nid]]
            nodes[nid]["layer"] = r
            layers[r].append(nid)

        preds: dict[str, list[str]] = {nid: [] for nid in comp_nodes}
        succs: dict[str, list[str]] = {nid: [] for nid in comp_nodes}
        for u, v, _w in raw_edge_records:
            if u in comp_set and v in comp_set:
                ru, rv = nodes[u]["layer"], nodes[v]["layer"]
                if ru < rv:
                    succs[u].append(v)
                    preds[v].append(u)
                elif rv < ru:
                    succs[v].append(u)
                    preds[u].append(v)

        pos_idx: dict[str, float] = {}
        for lyr in layers:
            for idx, nid in enumerate(lyr):
                pos_idx[nid] = float(idx)

        for sweep in range(10):
            if sweep % 2 == 0:
                for r in range(1, len(layers)):
                    scored = []
                    for nid in layers[r]:
                        nb = preds[nid]
                        bary = (
                            sum(pos_idx[p] for p in nb) / len(nb)
                            if nb
                            else pos_idx[nid]
                        )
                        scored.append((bary, 0 if nodes[nid]["kind"] == "place" else 1, nid))
                    scored.sort()
                    layers[r] = [nid for _, _, nid in scored]
                    for idx, nid in enumerate(layers[r]):
                        pos_idx[nid] = float(idx)
            else:
                for r in range(len(layers) - 2, -1, -1):
                    scored = []
                    for nid in layers[r]:
                        nb = succs[nid]
                        bary = (
                            sum(pos_idx[s] for s in nb) / len(nb)
                            if nb
                            else pos_idx[nid]
                        )
                        scored.append((bary, 0 if nodes[nid]["kind"] == "place" else 1, nid))
                    scored.sort()
                    layers[r] = [nid for _, _, nid in scored]
                    for idx, nid in enumerate(layers[r]):
                        pos_idx[nid] = float(idx)

        # ----------------------------------------- 3. CONTINUOUS COORDINATES
        coords: dict[str, tuple[float, float]] = {}
        if orient == "LR":
            x_gap = 68.0
            y_gap = 34.0
            layer_widths = [
                max((nodes[nid]["width"] for nid in lyr), default=PLACE_DIAMETER)
                for lyr in layers
            ]
            layer_x: list[float] = []
            cursor_x = 0.0
            for idx, lw in enumerate(layer_widths):
                if idx == 0:
                    layer_x.append(lw / 2.0)
                    cursor_x = lw
                else:
                    cx = cursor_x + x_gap + lw / 2.0
                    layer_x.append(cx)
                    cursor_x = cx + lw / 2.0

            y_pos: dict[str, float] = {}
            for lyr in layers:
                total_h = (
                    sum(nodes[nid]["height"] for nid in lyr)
                    + max(0, len(lyr) - 1) * y_gap
                )
                cur_y = -total_h / 2.0
                for nid in lyr:
                    nh = nodes[nid]["height"]
                    y_pos[nid] = cur_y + nh / 2.0
                    cur_y += nh + y_gap

            def _resolve_y(lyr: list[str]) -> None:
                if len(lyr) <= 1:
                    return
                for i in range(1, len(lyr)):
                    prev_n, cur_n = lyr[i - 1], lyr[i]
                    min_d = (nodes[prev_n]["height"] + nodes[cur_n]["height"]) / 2.0 + y_gap
                    if y_pos[cur_n] - y_pos[prev_n] < min_d:
                        y_pos[cur_n] = y_pos[prev_n] + min_d
                desired = sum(y_pos[n] for n in lyr) / len(lyr)
                actual = (y_pos[lyr[0]] + y_pos[lyr[-1]]) / 2.0
                shift = desired - actual
                for n in lyr:
                    y_pos[n] += shift

            for _ in range(8):
                for r in range(1, len(layers)):
                    for nid in layers[r]:
                        nb = preds[nid]
                        if nb:
                            target = sum(y_pos[p] for p in nb) / len(nb)
                            y_pos[nid] = 0.35 * y_pos[nid] + 0.65 * target
                    _resolve_y(layers[r])
                for r in range(len(layers) - 2, -1, -1):
                    for nid in layers[r]:
                        nb = succs[nid]
                        if nb:
                            target = sum(y_pos[s] for s in nb) / len(nb)
                            y_pos[nid] = 0.55 * y_pos[nid] + 0.45 * target
                    _resolve_y(layers[r])

            for r, lyr in enumerate(layers):
                for nid in lyr:
                    coords[nid] = (layer_x[r], y_pos[nid])
        else:
            # Top-to-Bottom ("TB")
            x_gap = 42.0
            y_gap = 64.0
            layer_heights = [
                max((nodes[nid]["height"] for nid in lyr), default=PLACE_DIAMETER)
                for lyr in layers
            ]
            layer_y: list[float] = []
            cursor_y = 0.0
            for idx, lh in enumerate(layer_heights):
                if idx == 0:
                    layer_y.append(lh / 2.0)
                    cursor_y = lh
                else:
                    cy = cursor_y + y_gap + lh / 2.0
                    layer_y.append(cy)
                    cursor_y = cy + lh / 2.0

            x_pos: dict[str, float] = {}
            for lyr in layers:
                total_w = (
                    sum(nodes[nid]["width"] for nid in lyr)
                    + max(0, len(lyr) - 1) * x_gap
                )
                cur_x = -total_w / 2.0
                for nid in lyr:
                    nw = nodes[nid]["width"]
                    x_pos[nid] = cur_x + nw / 2.0
                    cur_x += nw + x_gap

            def _resolve_x(lyr: list[str]) -> None:
                if len(lyr) <= 1:
                    return
                for i in range(1, len(lyr)):
                    prev_n, cur_n = lyr[i - 1], lyr[i]
                    min_d = (nodes[prev_n]["width"] + nodes[cur_n]["width"]) / 2.0 + x_gap
                    if x_pos[cur_n] - x_pos[prev_n] < min_d:
                        x_pos[cur_n] = x_pos[prev_n] + min_d
                desired = sum(x_pos[n] for n in lyr) / len(lyr)
                actual = (x_pos[lyr[0]] + x_pos[lyr[-1]]) / 2.0
                shift = desired - actual
                for n in lyr:
                    x_pos[n] += shift

            for _ in range(8):
                for r in range(1, len(layers)):
                    for nid in layers[r]:
                        nb = preds[nid]
                        if nb:
                            target = sum(x_pos[p] for p in nb) / len(nb)
                            x_pos[nid] = 0.35 * x_pos[nid] + 0.65 * target
                    _resolve_x(layers[r])
                for r in range(len(layers) - 2, -1, -1):
                    for nid in layers[r]:
                        nb = succs[nid]
                        if nb:
                            target = sum(x_pos[s] for s in nb) / len(nb)
                            x_pos[nid] = 0.55 * x_pos[nid] + 0.45 * target
                    _resolve_x(layers[r])

            for r, lyr in enumerate(layers):
                for nid in lyr:
                    coords[nid] = (x_pos[nid], layer_y[r])

        return coords

    main_coords = _layout_component(main_nodes, ranks)
    for nid, (cx, cy) in main_coords.items():
        nodes[nid]["x"] = cx
        nodes[nid]["y"] = cy

    if isolated_nodes:
        iso_coords = _layout_component(isolated_nodes, iso_ranks)
        if main_coords:
            if orient == "LR":
                main_max_y = max(
                    nodes[n]["y"] + nodes[n]["height"] / 2.0 for n in main_nodes
                )
                iso_min_y = min(
                    cy - nodes[n]["height"] / 2.0 for n, (_, cy) in iso_coords.items()
                )
                y_offset = (main_max_y + 96.0) - iso_min_y
                x_offset = 0.0
            else:
                main_max_x = max(
                    nodes[n]["x"] + nodes[n]["width"] / 2.0 for n in main_nodes
                )
                iso_min_x = min(
                    cx - nodes[n]["width"] / 2.0 for n, (cx, _) in iso_coords.items()
                )
                x_offset = (main_max_x + 110.0) - iso_min_x
                y_offset = 0.0
        else:
            x_offset, y_offset = 0.0, 0.0

        for nid, (cx, cy) in iso_coords.items():
            nodes[nid]["x"] = cx + x_offset
            nodes[nid]["y"] = cy + y_offset

    # --------------------------------------------------------- 4. BUILD EDGES
    edges: list[dict[str, Any]] = []
    for src_id, dst_id, weight in raw_edge_records:
        src_n = nodes[src_id]
        dst_n = nodes[dst_id]
        is_back = dst_n["layer"] <= src_n["layer"]
        is_bidir = (dst_id, src_id) in edge_pairs and src_id != dst_id
        edges.append(
            {
                "source_id": src_id,
                "target_id": dst_id,
                "weight": weight,
                "is_back_edge": is_back,
                "is_bidirectional": is_bidir,
                "source_label": src_n["label"] or ("τ" if src_n["is_silent"] else src_n["name"]),
                "target_label": dst_n["label"] or ("τ" if dst_n["is_silent"] else dst_n["name"]),
            }
        )

    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "place_count": len(raw_places),
            "transition_count": len(raw_transitions),
            "visible_transition_count": visible_t_count,
            "silent_transition_count": silent_t_count,
            "arc_count": len(edges),
            "initial_marking_places": im_names,
            "final_marking_places": fm_names,
            "initial_marking_text": im_text,
            "final_marking_text": fm_text,
            "orientation": orient,
        },
    }


__all__ = [
    "PLACE_DIAMETER",
    "SILENT_LENGTH",
    "SILENT_THICKNESS",
    "TRANSITION_HEIGHT",
    "compute_petri_net_layout",
]
