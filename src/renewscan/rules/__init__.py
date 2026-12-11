"""Jurisdiction rule packs: load, select and date-check them.

A rule pack is a YAML file in this folder. The customer chooses which packs to
check against; renewscan never decides which laws apply to a business.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from importlib import resources

import yaml

ALIASES = {
    "ca": "california", "california": "california",
    "ny": "new_york_state", "nys": "new_york_state", "new_york_state": "new_york_state",
    "nyc": "new_york_city", "new_york_city": "new_york_city",
    "la": "louisiana", "louisiana": "louisiana",
    "us": "federal", "federal": "federal", "ftc": "federal", "rosca": "federal",
}


@dataclass
class Rule:
    id: str
    title: str
    requirement: str
    quote: str
    citation: str
    source_url: str
    effective: dt.date | None
    status: str  # in_force | pending
    checks: list[str]
    pack: str = ""
    pack_name: str = ""
    audience: str = "b2c"

    def state(self, as_of: dt.date) -> str:
        """in_force, upcoming or pending, as of a date."""
        if self.status == "pending":
            return "pending"
        if self.effective and self.effective > as_of:
            return "upcoming"
        return "in_force"

    def days_until(self, as_of: dt.date) -> int | None:
        return (self.effective - as_of).days if self.effective and self.effective > as_of else None


@dataclass
class Pack:
    id: str
    name: str
    version: str
    audience: str
    source_note: str
    verified: str
    reviewed_by_lawyer: bool
    rules: list[Rule] = field(default_factory=list)


def available() -> list[str]:
    files = resources.files("renewscan.rules")
    return sorted(p.name[:-5] for p in files.iterdir() if p.name.endswith(".yaml"))


def load(pack_id: str) -> Pack:
    raw = resources.files("renewscan.rules").joinpath(f"{pack_id}.yaml").read_text("utf-8")
    d = yaml.safe_load(raw)
    pack = Pack(d["pack"], d["name"], str(d["version"]), d.get("audience", "b2c"), d.get("source_note", "").strip(),
                str(d.get("verified_from_primary_source", "")).lower(), bool(d.get("reviewed_by_lawyer")))
    for r in d["rules"]:
        pack.rules.append(Rule(
            id=r["id"], title=r["title"], requirement=" ".join(str(r["requirement"]).split()),
            quote=r.get("quote") or "", citation=r["citation"], source_url=r["source_url"],
            effective=r.get("effective"), status=r.get("status", "in_force"), checks=list(r.get("checks") or []),
            pack=pack.id, pack_name=pack.name, audience=pack.audience))
    return pack


def select(names: str | list[str] | None) -> list[Pack]:
    """Parse ``"ca,nyc"`` into packs. ``None`` or ``"all"`` means every pack."""
    if names is None or names == "all" or names == ["all"]:
        ids = available()
    else:
        if isinstance(names, str):
            names = [n for n in names.split(",") if n.strip()]
        ids = []
        for n in names:
            key = ALIASES.get(n.strip().lower(), n.strip().lower())
            if key not in available():
                raise ValueError(f"Unknown jurisdiction '{n}'. Available: {', '.join(available())} "
                                 f"(short names: ca, ny, nyc, la, us).")
            if key not in ids:
                ids.append(key)
    return [load(i) for i in ids]
