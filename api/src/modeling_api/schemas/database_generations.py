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
    wishes: str = Field(default="", max_length=4_000, description="What the rows should be like, in own words; may contain an SQL query to be tested.")
    rows: int = Field(default=10, ge=1, le=30, description="Rows for each main table unless the wishes say otherwise.")
    task: str = Field(default="", max_length=10_000, description="Task the model was drawn for.")
    model: str | None = Field(default=None, max_length=200, description="Language model of the AI server; without it the local model writes the rows.")


class TestDataModels(ApiSchema):
    models: list[str] = Field(description="Language models the AI server offers at the moment.")
    message: str | None = Field(default=None, description="Why there are none.")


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


class UserTestStart(ApiSchema):
    continues: bool = Field(default=False, description="Next round after a revision: the last case is tried again first.")
    task: str = Field(default="", max_length=10_000, description="Task the model was drawn for.")


class UserTestPrediction(ApiSchema):
    expectation: Literal["works", "fails", "unsure"]
    text: str = Field(min_length=1, max_length=2_000)


class UserTestExplanation(ApiSchema):
    text: str = Field(min_length=1, max_length=2_000)


class UserTestData(ApiSchema):
    model: str
    row_count: int


class UserTestRetest(ApiSchema):
    status: Literal["solved", "open", "unclear"]
    event: str
    statement: str


class UserTestField(ApiSchema):
    label: str
    value: str
    means: str | None = Field(description="What a reference stands for.")


class UserTestTask(ApiSchema):
    table: str
    kind: Literal["insert", "update", "delete", "search", "full"]
    situation: str
    question: str
    worded_by: str | None = Field(description="Language model; null for the plain texts of the case.")
    entry: str | None = Field(description="Row that is changed, deleted or looked at.")
    fields: list[UserTestField]


class UserTestOutcome(ApiSchema):
    occurred: bool
    statement: str
    answer: str | None = Field(description="Error message of the database.")
    row_count: int | None
    reflection: str
    table: str
    columns: list[str]
    rows: list[dict[str, str | None]]
    element_ids: list[str]


class UserTest(ApiSchema):
    """For the person who is to find the weakness: names neither rule nor repair, and the outcome only after the prediction."""

    id: str
    generation_id: str
    started_at: datetime
    round: int
    state: Literal["waiting", "running", "succeeded", "failed"]
    phase: Literal["structure", "preparing", "predict", "try", "explain", "revise", "clear", "failed"]
    stage: Literal["structure", "data", "check", "task"] | None = None
    message: str | None = None
    data: UserTestData | None = None
    retest: UserTestRetest | None = None
    not_observed: int | None = Field(default=None, description="Situations that the rows did not show.")
    task: UserTestTask | None = None
    prediction: UserTestPrediction | None = None
    outcome: UserTestOutcome | None = None
    explanation: str | None = None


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
