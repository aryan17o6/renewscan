"""Results. Language rule: findings are "possible gaps", never violations or compliance verdicts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"
    OK = "ok"  # the check found what it looked for

    @property
    def rank(self) -> int:
        return ["high", "medium", "low", "info", "ok"].index(self.value)


class Coverage(str, Enum):
    CHECKED = "checked"
    PARTIAL = "partly visible"
    NOT_REACHABLE = "not reachable without an account"


@dataclass
class RuleRef:
    id: str
    title: str
    citation: str
    quote: str
    source_url: str
    pack: str
    state: str  # in_force | upcoming
    days_until: int | None = None


@dataclass
class Finding:
    check: str
    title: str
    severity: Severity
    detail: str = ""
    suggestion: str = ""
    evidence: list[str] = field(default_factory=list)
    coverage: Coverage = Coverage.CHECKED
    confidence: str = "medium"
    rules: list[RuleRef] = field(default_factory=list)

    @property
    def upcoming_only(self) -> bool:
        return bool(self.rules) and all(r.state == "upcoming" for r in self.rules)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["severity"] = self.severity.value
        d["coverage"] = self.coverage.value
        return d


@dataclass
class Offer:
    url: str
    cta: str
    context: str
    price: str | None
    period: str | None
    trial: str | None


@dataclass
class ScanResult:
    target: str
    url: str
    scanned_at: str
    as_of: str
    jurisdictions: list[dict] = field(default_factory=list)
    selected_by_user: bool = False
    audience: str = "b2c"
    pages: dict[str, str] = field(default_factory=dict)  # url -> page type
    offers: list[Offer] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    mode: str = "static"
    scan_mode: str = "public"          # public | authorized
    authorized_by: str | None = None
    preflight: dict = field(default_factory=dict)
    stopped: str | None = None         # why the scan stopped early, if it did

    def gaps(self) -> list[Finding]:
        return sorted((f for f in self.findings if f.severity in (Severity.HIGH, Severity.MEDIUM, Severity.LOW)),
                      key=lambda f: (f.upcoming_only, f.severity.rank))

    def notes(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.INFO]

    def oks(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.OK]

    def counts(self) -> dict[str, int]:
        c = {s.value: 0 for s in Severity}
        for f in self.findings:
            c[f.severity.value] += 1
        return c

    def to_dict(self) -> dict:
        return {
            "tool": "renewscan", "notice": NOTICE, "target": self.target, "url": self.url,
            "scanned_at": self.scanned_at, "as_of": self.as_of, "mode": self.mode,
            "scan_mode": self.scan_mode, "authorized_by": self.authorized_by, "preflight": self.preflight,
            "stopped": self.stopped,
            "checked_against": self.jurisdictions, "jurisdictions_selected_by_user": self.selected_by_user,
            "audience": self.audience, "pages": self.pages, "counts": self.counts(),
            "offers": [asdict(o) for o in self.offers], "skipped": self.skipped, "errors": self.errors,
            "findings": [f.to_dict() for f in sorted(self.findings, key=lambda f: f.severity.rank)],
        }


NOTICE = ("renewscan is an automated technical check of publicly visible web pages. It is not legal advice, does not "
          "create a lawyer-client relationship, and does not determine whether any law applies to a business or "
          "whether a business complies with it. Findings are possible gaps to review. Rule packs are drafts based on "
          "primary sources and have not been reviewed by a lawyer.")
