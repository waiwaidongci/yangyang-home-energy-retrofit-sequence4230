"""Find feasible ordered job phases within the household's grant window and crew calendar."""
from functools import lru_cache

from . import availability, catalog, shortlist

REQUIRED = ("property_class", "goal", "grant_deadline", "budget", "area")
OPTIONAL = ("already_signed", "limit")
EXCLUSIVE = True
PREDECESSORS = {"survey": (), "fabric": ("survey",), "verify": ("fabric",), "handover": ("verify",)}
FIELDS = ("id", "phase", "property_classes", "area", "start_at", "end_at", "cost", "crew",
          "slots_remaining", "metered_area", "qualification")


def phase(value):
    if not isinstance(value, str) or value not in PREDECESSORS:
        raise ValueError("phase must be survey, fabric, verify or handover")
    return value


def normalize(row):
    catalog.exact(row, FIELDS)
    slot = availability.window(row["start_at"], row["end_at"])
    if slot.end - slot.start > 3 * 86400:
        raise ValueError("A crew slot cannot exceed three days")
    return {"id": catalog.identifier(row["id"], "id"), "phase": phase(row["phase"]),
            "property_classes": catalog.words(row["property_classes"], "property_classes", 6),
            "area": catalog.identifier(row["area"], "area").lower(), "start_at": slot.start, "end_at": slot.end,
            "cost": catalog.integer(row["cost"], "cost", 0, 250000), "crew": catalog.identifier(row["crew"], "crew"),
            "slots_remaining": catalog.integer(row["slots_remaining"], "slots_remaining", 0, 1),
            "metered_area": catalog.integer(row["metered_area"], "metered_area", 1, 10000),
            "qualification": catalog.integer(row["qualification"], "qualification", 0, 5)}


def prerequisites(goal):
    ordered = []
    def traverse(current):
        for parent in PREDECESSORS[current]:
            traverse(parent)
        if current not in ordered:
            ordered.append(current)
    traverse(goal)
    return ordered


def query(data):
    goal = phase(data["goal"])
    relevant = prerequisites(goal)
    signed = data.get("already_signed", [])
    if not isinstance(signed, list) or len(signed) >= len(relevant) or signed != relevant[:len(signed)]:
        raise ValueError("Already signed phases must be an initial prefix of the selected goal")
    return {"goal": goal, "already_signed": signed, "remaining": relevant[len(signed):],
            "property_class": catalog.identifier(data["property_class"], "property_class").lower(),
            "area": catalog.identifier(data["area"], "area").lower(),
            "grant_deadline": availability.clock(data["grant_deadline"], "grant_deadline"),
            "budget": catalog.integer(data["budget"], "budget", 0, 1000000),
            "limit": catalog.integer(data.get("limit", 4), "limit", 1, 8)}


def exclude(row, request, span, as_of):
    if row["area"] != request["area"] or request["property_class"] not in row["property_classes"]:
        return "service_area_or_property_type"
    if row["phase"] not in request["remaining"]:
        return "phase_outside_requested_path"
    if row["slots_remaining"] == 0:
        return "crew_capacity_used"
    if not span.start <= row["start_at"] < row["end_at"] <= min(span.end, request["grant_deadline"]):
        return "grant_or_request_window"
    if row["phase"] in ("fabric", "verify") and row["qualification"] < 3:
        return "qualification_missing"
    return None


def ranked_sequences(rows, request):
    remaining = request["remaining"]
    by_phase = {name: [row for row in rows if row["phase"] == name] for name in remaining}
    limit = request["limit"]

    def objective(items, quality_floor):
        return (items[-1]["end_at"], sum(item["cost"] for item in items),
                -min(quality_floor, *(item["qualification"] for item in items)), tuple(item["id"] for item in items))

    @lru_cache(maxsize=16384)
    def paths(index, earliest, ceiling, metered_area, quality_floor):
        output = []
        for row in by_phase[remaining[index]]:
            if row["start_at"] < earliest or row["cost"] > ceiling:
                continue
            if metered_area and row["metered_area"] < metered_area:
                continue
            if index + 1 == len(remaining):
                output.append((row,))
                continue
            area = metered_area or row["metered_area"]
            next_quality = min(quality_floor, row["qualification"])
            for path in paths(index + 1, row["end_at"], ceiling - row["cost"], area, next_quality):
                output.append((row, *path))
        return sorted(output, key=lambda items: objective(items, quality_floor))[:limit]

    return paths(0, 0, request["budget"], 0, 5)


def rank(rows, request, span, as_of):
    chosen = []
    for order, plan in enumerate(ranked_sequences(rows, request)):
        resources = [row["id"] for row in plan]
        total = sum(row["cost"] for row in plan)
        end = plan[-1]["end_at"]
        evidence = {"sequence": [{"phase": row["phase"], "crew": row["crew"], "start_at": row["start_at"],
                                  "end_at": row["end_at"]} for row in plan], "finish_at": end, "cost": total,
                    "grant_buffer_seconds": request["grant_deadline"] - end,
                    "remaining_budget": request["budget"] - total}
        chosen.append(shortlist.option("+".join(resources), resources, request["limit"] - order, evidence))
    return chosen


def phase_coverage(db, data):
    catalog.exact(data, ("area", "property_class", "grant_deadline"))
    area = catalog.identifier(data["area"], "area").lower()
    property_class = catalog.identifier(data["property_class"], "property_class").lower()
    deadline = availability.clock(data["grant_deadline"], "grant_deadline")
    active = catalog.current(db)
    counts = dict.fromkeys(PREDECESSORS, 0)
    for row in catalog.records(db, active["revision"]):
        if row["area"] == area and property_class in row["property_classes"] and row["end_at"] <= deadline:
            counts[row["phase"]] += row["slots_remaining"]
    return active | {"area": area, "phase_slots": counts, "missing": [step for step, count in counts.items() if not count]}


ACTIONS = {"inspect-grant-phase-coverage": phase_coverage}


def critical_path(db, data):
    catalog.exact(data, (*REQUIRED, "start_at", "end_at", "as_of"), OPTIONAL)
    request = query({key: data[key] for key in (*REQUIRED, *OPTIONAL) if key in data})
    as_of = availability.clock(data["as_of"], "as_of")
    span = availability.window(data["start_at"], data["end_at"])
    active = catalog.current(db)
    blocked = availability.blockers(db, span, as_of)
    from .commitments import occupied
    busy = occupied(db, span)
    reasons = {step: {} for step in request["remaining"]}
    candidates = []
    for row in catalog.records(db, active["revision"]):
        if row["phase"] not in reasons:
            continue
        reason = "availability_notice" if row["id"] in blocked else None
        if row["id"] in busy:
            reason = "crew_slot_committed"
        reason = reason or exclude(row, request, span, as_of)
        if reason:
            per_phase = reasons[row["phase"]]
            per_phase[reason] = per_phase.get(reason, 0) + 1
        else:
            candidates.append(row)
    options = rank(candidates, request, span, as_of)
    return active | {"rejected": reasons, "reachable": bool(options),
                     "earliest_finish": options[0]["evidence"]["finish_at"] if options else None}


ACTIONS["inspect-grant-critical-path"] = critical_path
