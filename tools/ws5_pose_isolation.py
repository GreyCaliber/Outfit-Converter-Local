"""P17h audit Steel slider directions under Tier 3 pose pins."""
from itertools import combinations

import numpy as np

from ws5_authored_interaction import POSES
from ws5_slider_fit import RANK_TOL, eligible_fields, witness_direction

PAIR = ("Breasts", "BreastsNewSH")
BREAST_SUPPORT = ("BreastGravity2", "BreastsSmall", "DoubleMelon")
WINTER = "BustierXL@1"
ISOLATE_PLUS = ("PlusOnBaphomet@0", "PlusOnBaphomet@1")
AUGMENT = (*BREAST_SUPPORT, "BreastsSmall2", "BreastHeight", "BreastCenter",
           "BreastWidth", "BreastsTogether", "BreastsFantasy", "BreastTopSlope")


def inspect(weights, keys, names, pinned, focus):
    index = keys.index(focus)
    rows = [keys.index(key) for key in pinned]
    try:
        direction = witness_direction(weights, rows, index)
    except ValueError:
        direction = None
    pinned_rank = np.linalg.matrix_rank(weights[rows], tol=RANK_TOL)
    return dict(fields=list(names), pinned=list(pinned), pinned_rank=int(pinned_rank),
                direction=None if direction is None else dict(zip(names, direction.tolist())),
                response=None if direction is None else dict(zip(keys, (weights @ direction).tolist())),
                norm=None if direction is None else float(np.linalg.norm(direction)))


def run(state):
    guards = state["capture"]["guards"]
    keys = [guard["pose_key"] for guard in guards]
    tier3 = tuple(key for key in keys if key.startswith("Tier3:"))
    if not tier3 or not set(POSES) <= set(keys):
        raise ValueError("Expected Tier 3 and the four authored-field anchors")
    eligible = eligible_fields(state, guards)
    authored = state["capture"]["trace"]["sliders"]
    if not set((*PAIR, *BREAST_SUPPORT)) <= set(eligible):
        raise ValueError("Expected eligible local breast fields")
    if any(authored[name]["path"] != "authored_upgrade" for name in (*PAIR, *BREAST_SUPPORT)):
        raise ValueError("Expected authored-derived breast fields")

    def weights(names):
        return np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])

    variants = {}
    for name, fields in (("pair", PAIR), ("pair_and_gravity", (*PAIR, "BreastGravity2")),
                         ("authored_breast_fields", (*PAIR, *BREAST_SUPPORT)), ("all_eligible", eligible)):
        weights_for_set = weights(fields)
        variants[name] = dict(
            tier3=inspect(weights_for_set, keys, fields, tier3, WINTER),
            tier3_and_plus=inspect(weights_for_set, keys, fields, (*tier3, *ISOLATE_PLUS), WINTER))
    strict_pins = (*tier3, *ISOLATE_PLUS, "BustierXL@0")
    choices = [name for name in AUGMENT if name in eligible and authored.get(name, {}).get("path") == "authored_upgrade"]
    shortlist = []
    tested = 0
    for size in range(1, min(4, len(choices)) + 1):
        feasible = []
        for additions in combinations(choices, size):
            fields = (*PAIR, *additions)
            tested += 1
            result = inspect(weights(fields), keys, fields, strict_pins, WINTER)
            if result["direction"] is None or any(abs(val) <= RANK_TOL for val in result["direction"].values()):
                continue
            result["largest_panel_response"] = max(abs(value) for value in result["response"].values())
            feasible.append(result)
        if feasible:
            shortlist = sorted(feasible, key=lambda item: (item["norm"], item["fields"]))[:3]
            break
    # Check whether configured Winter and the Tier 3 anchor have identical editable pose rows.
    all_weights = weights(eligible)
    exact = all_weights[keys.index("WinterOnBustierExact@1")]
    tied = [key for key in tier3 if np.array_equal(exact, all_weights[keys.index(key)])]
    local_fields = (*PAIR, *choices)
    local_weights = weights(local_fields)
    local_exact = local_weights[keys.index("WinterOnBustierExact@1")]
    tied_local = [key for key in tier3 if np.array_equal(local_exact, local_weights[keys.index(key)])]
    return dict(selected="h9b", reason="slider_span_diagnostic", variants=variants,
                configured_winter_equal_rows=tied, augmented_subsets_tested=tested,
                configured_winter_equal_local_rows=tied_local,
                strict_local_span=inspect(local_weights, keys, local_fields, strict_pins, WINTER),
                strict_all_eligible=inspect(all_weights, keys, eligible, strict_pins, WINTER),
                strict_pin_shortlist=shortlist, strict_pins=list(strict_pins),
                pair_rows={key: weights(PAIR)[keys.index(key)].tolist() for key in (*tier3, *POSES)})
