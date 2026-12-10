import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Label = Annotated[str, Field(min_length=1, max_length=180, pattern=r"\S")]
Text = Annotated[str, Field(min_length=1, max_length=12000, pattern=r"\S")]
Clock = StrictInt | StrictStr
DISCLOSURE = (
    "SIGNALFORGE is an educational research prototype. Its outputs are not investment "
    "advice, recommendations, or promises of returns. All portfolio activity is "
    "simulated paper trading. Forecasts are uncertain and may be wrong."
)
MODEL = "signalforge-rules/1.0"
POLICY = "extractive-tribunal/1.0"


class Columns(Contract):
    entity: Label
    time: Label
    passage: Label | None = None
    source_id: Label | None = None
    available: Label | None = None
    sector: Label | None = None
    close: Label | None = None

    @model_validator(mode="after")
    def has_observation(self):
        if not (self.passage or self.close):
            raise ValueError("Map a passage or a closing price.")
        return self


class SourceFile(Contract):
    file: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,150}\.(csv|jsonl)$")]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    source_type: Label
    admission: Literal["primary", "secondary", "judge_reference"]
    columns: Columns


class Target(Contract):
    definition: Text
    horizon: Label
    benchmark: Label
    source_locator: Label
    # The rule model predicts a binary favorable-return event only.
    kind: Literal["positive_return", "outperformance"]


class Manifest(Contract):
    schema_version: Literal[1]
    dataset_id: Label
    clock: Literal["ordinal", "iso8601"]
    cutoff: Clock
    cutoff_source: Label
    target: Target | None = None
    files: Annotated[list[SourceFile], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_files(self):
        if len({f.file.casefold() for f in self.files}) != len(self.files):
            raise ValueError("Repeated source file.")
        return self


class Limits(Contract):
    position: float = Field(default=0.2, gt=0, le=1)
    sector: float = Field(default=0.35, gt=0, le=1)
    gross: float = Field(default=0.8, gt=0, le=1)
    max_drawdown: float = Field(default=0.1, gt=0, le=1)


class ShockInput(Contract):
    @model_validator(mode="after")
    def valid_unicode(self):
        for name, value in self.model_dump().items():
            if value is None:
                continue
            value.encode("utf-8")
            # Identifiers are shown and compared verbatim, so control and invisible formatting
            # characters (bidi overrides, zero-width joiners) could make two IDs look alike. The
            # passage keeps them, because the integrity gate quarantines hidden text.
            if name != "passage" and any(unicodedata.category(c) in ("Cc", "Cf") for c in value):
                raise ValueError("Identifiers cannot contain control or invisible formatting characters.")
        return self

    event_id: Label
    entity_code: Label
    passage: Text
    reference_id: Label | None = None


class Evidence(Contract):
    evidence_id: str
    document_id: str
    source_id: str
    entity_code: str
    source_type: str
    passage: str
    content_hash: str
    event_time: str | int | None
    available_time: str | int | None
    trust_status: Literal["admissible", "needs_corroboration", "quarantined"]
    reasons: list[str]
    file_name: str
    record_locator: str
    sector: str | None = None
    close: float | None = None
    close_locator: str | None = None


class Proposal(Contract):
    claim: str
    evidence_ids: list[str]
    start: int
    end: int
    issue: str
    polarity: Literal[-1, 0, 1]


class Perspective(Contract):
    role: Literal["Bull", "Bear", "Forensic"]
    proposals: list[Proposal]
    findings: list[str]
    flagged_evidence: list[str] = []
    invalidation: str


class Claim(Proposal):
    claim_id: str
    claim_type: Literal["fact"] = "fact"
    support_status: Literal["supported", "insufficient", "contradicted"]
    reason: str
    conflicting_evidence: list[str] = []


class Judge(Contract):
    role: Literal["Judge"] = "Judge"
    decision: Literal["favorable", "unfavorable", "abstain"]
    rationale: str
    supporting_claims: list[str]
    dissenting_claims: list[str]
    score: float


class Forecast(Contract):
    forecast_id: str
    prior_forecast_id: str | None
    entity_code: str
    view: Literal["historical", "live"]
    target: Target
    probability: float
    direction: Literal["favorable", "unfavorable"]
    evidence_snapshot_id: str
    model_version: str = MODEL
    prompt_version: str = POLICY
    created_at: str
    status: Literal["unresolved"] = "unresolved"
    calibration: str = "Unevaluated heuristic probability."
    disclosure: str = DISCLOSURE
