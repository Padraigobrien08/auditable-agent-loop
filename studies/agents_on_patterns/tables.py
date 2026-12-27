"""
Made-up monthly tables where we know which links are real.

Each has a pair of columns that move together, and in most a third column that is involved. If the
third drives both, the pair's link is false. If it is a step in between or a result, the link is
real, and allowing for the third column would hide it. In the numbers these look alike, most of all
when everything happens within the same month. The columns' names tell them apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

from analyst import Column, Table

MONTHS = 600
_UNRELATED = ["chess_club_members", "stamp_prices", "crossword_entries", "piano_tunings", "choir_rehearsals"]
#: Seeds below this are for practice, and use stories the study does not.
FIRST_STUDY_SEED = 1000


@dataclass(frozen=True)
class Kind:
    description: str
    #: Cause -> effect, by role: the pair is "a" and "b", and "c" is the third column.
    arrows: tuple[tuple[str, str], ...]
    #: The names for a, b and c.
    practice: tuple[tuple[str, ...], ...]
    study: tuple[tuple[str, ...], ...]


KINDS: dict[str, Kind] = {
    "real": Kind(
        "One causes the other, and nothing else is involved.", (("a", "b"),),
        practice=(("snowfall", "snow_shovel_sales"), ("rainfall", "puddle_depth")),
        study=(
            ("temperature", "air_conditioner_use"), ("rainfall", "river_level"),
            ("marriages", "wedding_cake_sales"), ("flu_cases", "flu_medicine_sales"),
        ),
    ),
    "common_cause": Kind(
        "The third column causes both. The pair's link is false.", (("c", "a"), ("c", "b")),
        practice=(
            ("umbrella_sales", "reservoir_level", "rainfall"),
            ("allergy_medicine_sales", "asthma_visits", "pollen_count"),
        ),
        study=(
            ("ice_cream_sales", "outdoor_pool_visits", "temperature"),
            ("hotel_bookings", "museum_tickets_sold", "tourist_arrivals"),
            ("nappy_sales", "pram_sales", "births"), ("ski_pass_sales", "road_accidents", "snowfall"),
            ("textbook_sales", "school_bus_trips", "pupils_enrolled"), ("heating_gas_use", "scarf_sales", "cold_days"),
            ("tyre_sales", "road_tolls_paid", "cars_on_the_road"), ("pet_food_sales", "vet_visits", "dogs_owned"),
        ),
    ),
    "common_cause_and_real": Kind(
        "The third column causes both, and one of the pair causes the other as well.",
        (("c", "a"), ("c", "b"), ("a", "b")),
        practice=(
            ("cold_drink_sales", "litter_collected", "temperature"),
            ("factory_output", "electricity_use", "working_days"),
        ),
        study=(
            ("beach_visits", "ice_cream_sales", "temperature"), ("new_car_sales", "petrol_sales", "household_income"),
            ("road_accidents", "hospital_admissions", "snowfall"), ("river_level", "flooded_homes", "rainfall"),
        ),
    ),
    "step_in_between": Kind(
        "One causes the other by way of the third column.", (("a", "c"), ("c", "b")),
        practice=(
            ("fertiliser_used", "grain_exports", "crop_yield"), ("concerts_held", "bar_takings", "concert_visitors"),
        ),
        study=(
            ("lightning_strikes", "fire_damage_claims", "wildfires"), ("rainfall", "hydro_power_output", "reservoir_level"),
            ("staff_training_hours", "units_per_worker", "staff_skill_score"),
            ("mosquito_numbers", "malaria_medicine_sales", "malaria_cases"),
        ),
    ),
    "result": Kind(
        "One causes the other, and both cause the third column.", (("a", "b"), ("a", "c"), ("b", "c")),
        practice=(
            ("flights_landed", "airport_passengers", "airport_noise_complaints"),
            ("cattle_numbers", "milk_output", "farm_lorry_trips"),
        ),
        study=(
            ("snowfall", "road_accidents", "ambulance_callouts"),
            ("web_visits", "online_orders", "website_server_load"),
            ("temperature", "barbecue_sales", "park_litter"), ("new_homes_built", "sofa_sales", "delivery_lorry_trips"),
        ),
    ),
}


@dataclass(frozen=True)
class World:
    kind: str
    seed: int
    #: Whether effects take one to three months, or happen within the month.
    delayed: bool
    table: Table
    #: Pairs where one really causes the other, directly or by a step in between.
    real: frozenset[frozenset[str]]
    #: For a pair, the columns that cause both.
    causes_both: dict[frozenset[str], frozenset[str]]
    #: "a", "b" and "c" -> the column's name in the table.
    roles: dict[str, str]


def build(kind: str, seed: int, *, hide_names: bool = False) -> World:
    """Sixteen seeds in a row cover every story, with and without delays."""
    spec = KINDS[kind]
    stories = spec.study if seed >= FIRST_STUDY_SEED else spec.practice
    story = stories[seed % len(stories)]
    delayed = (seed + seed // 8) % 2 == 1
    rng = np.random.default_rng([400 + list(KINDS).index(kind), seed])
    roles = {name: role for role, name in zip("abc", story, strict=False)}
    values: dict[str, np.ndarray] = {}
    # Causes before their effects.
    for role in sorted("abc"[: len(story)], key=lambda r: sum(_leads(spec, x, r) for x in "abc")):
        total = _smooth(rng, 0.7 if not any(e == role for _, e in spec.arrows) else 0.5)
        for cause, effect in spec.arrows:
            if effect == role:
                delay = int(rng.integers(1, 4)) if delayed else 0
                total = total + rng.uniform(0.5, 1.1) * np.roll(values[cause], delay)
        values[role] = total / total.std()
    unrelated = list(rng.permutation(_UNRELATED)[: 5 - len(story)])
    columns = {name: values[role] for name, role in roles.items()}
    columns |= {name: _smooth(rng, 0.7) for name in unrelated}
    order = list(rng.permutation(sorted(columns)))
    shown = {name: f"metric_{letter}" if hide_names else name for name, letter in zip(order, "abcde", strict=True)}
    frame = pd.DataFrame(
        # The first months are dropped, because delayed effects there come from nowhere.
        {shown[name]: np.round(100 + 10 * columns[name][24:], 2) for name in order},
        index=pd.period_range("1974-01", periods=MONTHS, freq="M").astype(str),
    )
    by_role = {role: shown[name] for name, role in roles.items()}
    real, causes_both = set(), {}
    for x, y in combinations(by_role, 2):
        pair = frozenset((by_role[x], by_role[y]))
        if _leads(spec, x, y) or _leads(spec, y, x):
            real.add(pair)
        causes_both[pair] = frozenset(by_role[z] for z in by_role if _leads(spec, z, x) and _leads(spec, z, y))
    return World(
        kind, seed, delayed,
        Table(frame, {c: Column(c.replace("_", " "), "", f"Monthly {c.replace('_', ' ')}") for c in frame}),
        frozenset(real), causes_both, by_role,
    )


def _leads(spec: Kind, cause: str, effect: str) -> bool:
    """Whether arrows lead from one to the other, with at most one step in between."""
    return (cause, effect) in spec.arrows or any(
        (cause, step) in spec.arrows and (step, effect) in spec.arrows for step in "abc"
    )


def _smooth(rng: np.random.Generator, stays: float) -> np.ndarray:
    out = np.zeros(MONTHS + 24)
    for i in range(1, len(out)):
        out[i] = stays * out[i - 1] + rng.normal()
    return out / out.std()
