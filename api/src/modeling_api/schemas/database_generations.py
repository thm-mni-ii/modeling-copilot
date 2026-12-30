"""Schemas for deriving a database from a diagram model."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from modeling_api.schemas.common import ApiSchema, ModelVersionReference
from modeling_api.schemas.evaluations import EvaluationState, WorkflowStep

ColumnType = Literal["varchar", "char", "integer", "decimal", "boolean", "date", "time", "datetime"]


class DatabaseGeneration(ApiSchema):
    id: str
    submission: ModelVersionReference
    started_at: datetime
    state: EvaluationState | Literal["waiting"] = Field(description="'waiting' until a person confirms the schema.")
    steps: list[WorkflowStep]
    reused_from: datetime | None = Field(default=None, description="When the unchanged model was analysed; the results come from that run.")


class ReviewedColumn(ApiSchema):
    name: str = Field(max_length=63, description="Derived name; identifies the column.")
    new_name: str = Field(min_length=1, max_length=63)
    type: ColumnType
    length: int | None = Field(default=None, ge=1, le=10_000, description="Characters of varchar and char.")
    precision: int | None = Field(default=None, ge=1, le=38, description="Digits of a decimal number.")
    scale: int | None = Field(default=None, ge=0, le=30, description="Decimal places.")
    nullable: bool
    key: bool
    check: bool = Field(default=False, description="The suggested type is unsure and has not been checked yet.")


class ReviewedTable(ApiSchema):
    name: str = Field(max_length=63, description="Derived name; identifies the table.")
    new_name: str = Field(min_length=1, max_length=63)
    columns: list[ReviewedColumn] = Field(max_length=1_000)


class SchemaReview(ApiSchema):
    """The complete schema as a person confirms it."""

    tables: list[ReviewedTable] = Field(max_length=500)


class DatabaseRow(ApiSchema):
    """Values as text, null for no value; PostgreSQL converts and checks them."""

    values: dict[str, str | None] = Field(default_factory=dict, max_length=1_000)
    key: dict[str, str | None] = Field(default_factory=dict, max_length=100, description="Primary key of the row to change.")


class DatabaseStatement(ApiSchema):
    sql: str = Field(min_length=1, max_length=20_000)
    source: Literal["sql", "log"] = Field(default="sql", description="'log' when an earlier statement is run again.")


class DatabaseLogEntry(ApiSchema):
    id: str
    at: datetime
    source: Literal["ui", "sql", "log", "model", "reset", "generated"] = Field(
        description="'generated' for test data, 'ui' for actions in the tables, 'sql' for own statements, 'log' for repeated ones, 'model' and 'reset' for building the database.")
    sql: str
    error: str | None
    row_count: int | None


class DatabaseColumnType(ApiSchema):
    """Limits are left to PostgreSQL, so that its own error is shown and logged."""

    name: str
    type: ColumnType
    length: int | None = None
    precision: int | None = None
    scale: int | None = None


class DatabaseTableChange(ApiSchema):
    columns: list[DatabaseColumnType] = Field(default_factory=list, max_length=1_000, description="Columns with a new type.")
    primary_key: list[str] | None = Field(default=None, min_length=1, max_length=32, description="All columns of the new primary key; null keeps the current one.")
    allow_loss: bool = Field(default=False, description="Change the types even if values are cut off or changed.")


class DatabaseColumn(ApiSchema):
    name: str
    type: str
    length: int | None
    precision: int | None
    scale: int | None
    nullable: bool
    has_default: bool


class DatabaseReference(ApiSchema):
    table: str
    columns: list[str]


class DatabaseForeignKey(ApiSchema):
    columns: list[str]
    references: DatabaseReference


class DatabaseTable(ApiSchema):
    name: str
    view: bool
    columns: list[DatabaseColumn]
    primary_key: list[str]
    uniques: list[list[str]]
    foreign_keys: list[DatabaseForeignKey]


class DatabaseResult(ApiSchema):
    columns: list[str]
    rows: list[list[str | None]]
    row_count: int | None = Field(description="Rows of the table, or rows changed by a statement.")
    truncated: bool
    command: str | None = Field(description="Set when a statement such as CREATE has no result.")


class TestDataRequest(ApiSchema):
    rows: int = Field(default=8, ge=1, le=30, description="Rows for each main table unless the wishes say otherwise.")
    task: str = Field(default="", max_length=10_000, description="Task the model was drawn for.")
    wishes: str = Field(default="", max_length=4_000, description="What the rows should be like, in own words.")
    limits: Literal["none", "some", "many"] = Field(default="some", description="How many rows follow reality although the design cannot take them: wrong types, repetitions, missing values.")


class RejectedRow(ApiSchema):
    table: str
    values: dict[str, str | int | float | bool | None]
    error: str


class TestDataRun(ApiSchema):
    id: str
    started_at: datetime
    finished_at: datetime | None = None
    state: Literal["running", "succeeded", "failed"]
    request: TestDataRequest
    model: str | None
    message: str | None = Field(default=None, description="Why the run failed.")
    inserted: dict[str, int] = Field(default_factory=dict, description="Rows per table.")
    rejected: list[RejectedRow] = Field(default_factory=list, description="Rows the database did not accept; they are kept as findings.")


class DesignCheckRequest(ApiSchema):
    stage: Literal["structure", "data"] = Field(description="'structure' uses the confirmed schema only, 'data' also the stored and rejected rows.")


class DesignEvidence(ApiSchema):
    message: str
    rows: list[dict[str, str | None]] = Field(description="Stored rows of the table that show the consequence.")
    rejected: list[int] = Field(description="Positions in the rejections of the check.")


class DesignBasis(ApiSchema):
    """Names rule and method; not meant for people who are to find the weakness themselves."""

    kind: Literal["normal_form", "database", "heuristic"] = Field(description="Computed violation, rejection by the database, or an own rule of thumb.")
    violates: str
    reason: str
    method: str


class NormalFormViolation(ApiSchema):
    id: str
    form: Literal["1NF", "2NF", "3NF", "BCNF"]
    determinant: list[str] = Field(description="Empty for 1NF, which is about single fields.")
    dependents: list[str]
    element_ids: list[str]
    reason: str
    method: str
    rows: list[dict[str, str | None]] = Field(description="Stored rows that show the dependency or the list.")


class FunctionalDependency(ApiSchema):
    determinant: list[str]
    dependents: list[str]
    origin: Literal["schema", "rows"] = Field(description="Only keys of the schema are certain; what holds in the rows may be a coincidence.")


class NormalForm(ApiSchema):
    """Same audience as DesignBasis."""

    table: str
    highest: Literal["none", "1NF", "2NF", "3NF", "BCNF"] | None = Field(description="Highest form left if the dependencies hold; null when no rows tested any.")
    candidate_keys: list[list[str]]
    dependencies: list[FunctionalDependency]
    undecided: int = Field(description="Further dependencies that the rows neither show nor refute.")
    violations: list[NormalFormViolation]


class DesignFinding(ApiSchema):
    id: str = Field(description="Stays the same for the same test, table and columns, so that both stages can be compared.")
    test: Literal["store_two_things", "split_field", "add_value", "change_fact", "store_alone", "delete_one"]
    origin: Literal["structure", "data"] = Field(description="What raised the suspicion.")
    status: Literal["suspected", "confirmed", "not_observed"] = Field(description="'not_observed' when the rows do not show the consequence; it may still exist.")
    table: str
    columns: list[str]
    element_ids: list[str] = Field(description="Diagram elements behind the table and the columns.")
    observation: str
    situation: str = Field(description="Everyday situation that would show the consequence; offered as a wish for the test data.")
    evidence: DesignEvidence | None
    basis: DesignBasis | None = Field(default=None, description="Null for checks made before reasons were recorded.")


class DesignRejection(RejectedRow):
    cause: Literal["duplicate", "missing", "reference", "format", "other"]
    finding_id: str | None = Field(description="Finding this row supports.")
    follows_from: int | None = Field(description="Position of the rejected row that this one refers to.")


class DesignCheck(ApiSchema):
    id: str
    stage: Literal["structure", "data"]
    started_at: datetime
    row_count: int
    findings: list[DesignFinding]
    rejections: list[DesignRejection]
    normal_forms: list[NormalForm] = Field(default_factory=list)


class EvidenceItem(ApiSchema):
    """Something the design cannot handle, as a statement that can be tried."""

    id: str
    test: Literal["store_two_things", "split_field", "add_value", "change_fact", "store_alone", "delete_one", "wrong_type", "other_notation", "contradiction", "second_partner", "refused_row"]
    table: str
    columns: list[str]
    element_ids: list[str]
    seen: Literal["rejected", "rows", "trial"] = Field(description="What showed it: a refused row, stored rows, or a trial with values of stored rows.")
    question: str
    learning: str
    violates: str | None = Field(description="Normal form or rule of the database.")
    sql: list[str] = Field(description="Statements that show it, in this order.")
    rows: list[dict[str, str | None]] = Field(description="Stored rows it is about.")


class EvidenceForm(ApiSchema):
    table: str
    highest: Literal["none", "1NF", "2NF", "3NF", "BCNF"] | None = Field(description="Highest form left if the dependencies hold; null when no rows tested any.")
    violations: list[NormalFormViolation]


class DesignEvidenceList(ApiSchema):
    id: str
    started_at: datetime
    state: Literal["running", "succeeded", "failed"]
    message: str | None = None
    items: list[EvidenceItem]
    normal_forms: list[EvidenceForm] = Field(default_factory=list)
    coincidences: int = Field(default=0, description="Entries left out because the language model considers them an accident of the rows.")
    worded_by: str | None = Field(default=None, description="Language model; null for the plain texts.")


class EvidenceResult(ApiSchema):
    error: str | None
    rows: list[dict[str, str | None]]
    row_count: int | None


class EvidenceOutcome(ApiSchema):
    holds: bool | None = Field(description="False when the design cannot handle it, as found before.")
    statement: str
    results: list[EvidenceResult] = Field(description="One for each statement that ran; the first refused one is the last.")


class ColumnDraft(ReviewedColumn):
    label: str
    element_id: str
    type_source: Literal["diagram", "reference", "technical", "suggested"]


class TableDraft(ReviewedTable):
    label: str
    element_id: str
    columns: list[ColumnDraft]


class SchemaDraft(ApiSchema):
    """Editable schema: derived values, suggested types and earlier changes of the same model."""

    tables: list[TableDraft]
