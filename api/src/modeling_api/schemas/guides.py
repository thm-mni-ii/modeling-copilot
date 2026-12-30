"""Schemas for the pirate's step-by-step guide: the authored steps and the learner's view of them."""

from datetime import datetime
from typing import Annotated, Literal

from lxml import etree
from pydantic import Field, model_validator

from modeling_api.schemas.common import ApiSchema, Name

BASE_CELLS = ("0", "1", "2")
# Used as MongoDB field names in the learner's progress.
GuideStepId = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
GuideHtml = Annotated[str, Field(max_length=20_000)]
GuideTone = Literal["normal", "note", "tip", "important", "attention"]


def parse_reference(xml: str) -> etree._Element:
    return etree.fromstring(xml.encode(), etree.XMLParser(resolve_entities=False, no_network=True))


class GuideValidation(ApiSchema):
    """Syntax check while this step is active; overrides the mode of the task."""

    mode: Literal["free", "informative", "validating", "preventive"]
    report_incomplete: bool = Field(default=False, description="Whether missing connections count as problems.")


class GuideCell(ApiSchema):
    cell_id: str = Field(min_length=1, max_length=255)
    any_label: bool = Field(default=False, description="Accept every label on an element of this type.")


class GuideStep(ApiSchema):
    id: GuideStepId
    html: GuideHtml
    tone: GuideTone = "normal"
    hint: GuideHtml | None = None
    success: GuideHtml | None = Field(
        default=None, description="Praise; with it the pirate waits for the learner before the next step.",
    )
    validation: GuideValidation = GuideValidation(mode="free")
    trigger: Literal["auto", "button"] = "auto"
    button: str = Field(default="Weiter", min_length=1, max_length=60)
    cells: list[GuideCell] = Field(default_factory=list, max_length=200)
    allow_extras: bool = True
    feedback: Literal["full", "hidden"] = Field(
        default="full", description="hidden: learners only hear that something is still wrong, never what or where.",
    )


class TaskGuide(ApiSchema):
    """Ordered steps over one reference model; each step lists everything it expects on the canvas."""

    reference_xml: str = Field(max_length=2_000_000)
    steps: list[GuideStep] = Field(max_length=100)

    @model_validator(mode="after")
    def is_consistent(self) -> "TaskGuide":
        if len({step.id for step in self.steps}) != len(self.steps):
            raise ValueError("Guide step ids must be unique.")
        try:
            root = parse_reference(self.reference_xml)
        except etree.XMLSyntaxError as error:
            raise ValueError("The reference model is not valid XML.") from error
        cells = {cell.get("id"): cell for cell in root.iter("Cell")}
        if not cells.keys() >= {*BASE_CELLS}:
            raise ValueError("The reference model needs the modeling and the feedback layer.")
        for step in self.steps:
            if (step.trigger == "auto") != bool(step.cells):
                raise ValueError("Checked steps need cells, steps with a button have none.")
            ids = {row.cell_id for row in step.cells}
            if not all(cells[identity].get("connectionId") or cells[identity].get("diagramElementType")
                       for identity in ids & cells.keys() - {*BASE_CELLS}):
                raise ValueError(f"Step {step.id} refers to cells that are no model elements.")
            if len(ids) != len(step.cells) or ids & {*BASE_CELLS} or not ids <= cells.keys():
                raise ValueError(f"Step {step.id} refers to unknown or repeated cells.")
            for identity in ids:
                ends = {cells[identity].get("source"), cells[identity].get("target")} - {None}
                if not ends <= ids:
                    raise ValueError(f"Step {step.id} contains a connection without its elements.")
        return self


class StartModel(ApiSchema):
    """What learners find on the canvas; cells keep the ids of the complete solution."""

    xml: str = Field(min_length=1, max_length=2_000_000)
    protected: bool = Field(default=False, description="Whether given elements can only be moved and connected.")


class TaskVariant(TaskGuide):
    """One way to work on the complete task: its own text, a start model and steps, each optional.

    Self-contained on purpose: a generated decomposition is the same object as an authored one.
    """

    id: GuideStepId
    name: Name
    learning_goal: str = Field(default="", max_length=2_000)
    content_html: str | None = Field(default=None, max_length=2_000_000, description="Null uses the complete task text.")
    show_text: bool = Field(default=True, description="Whether learners see the text next to the steps; it always appears once they are finished.")
    start_model: StartModel | None = None

    @model_validator(mode="after")
    def start_is_readable(self) -> "TaskVariant":
        if self.start_model is None:
            return self
        try:
            cells = {cell.get("id") for cell in parse_reference(self.start_model.xml).iter("Cell")}
        except etree.XMLSyntaxError as error:
            raise ValueError("The start model is not valid XML.") from error
        if not cells >= {*BASE_CELLS}:
            raise ValueError("The start model needs the modeling and the feedback layer.")
        return self


class TaskVariantView(ApiSchema):
    """What learners receive of their variant besides its text."""

    id: GuideStepId
    start_model: StartModel | None
    show_text: bool


class GuideStepView(ApiSchema):
    """What a learner may know about a step: never its cells or the reference model."""

    id: str
    html: str
    tone: GuideTone
    hint: str | None
    success: str | None
    validation: GuideValidation
    trigger: Literal["auto", "button"]
    button: str
    feedback: Literal["full", "hidden"]
    required: dict[str, int] = Field(description="Elements and connections needed at least, by type; empty for hidden feedback.")
    min_changes: int = Field(description="Objects that have to differ from the start model at least; 0 for hidden feedback.")
    done: bool
    hint_shown: bool


class GuideContext(ApiSchema):
    steps: list[GuideStepView]
    completed: bool


class GuideStepState(ApiSchema):
    done_at: datetime | None = None
    hint_at: datetime | None = None


class GuideStepAction(ApiSchema):
    action: Literal["acknowledge", "hint"]


class StartGuideCheck(ApiSchema):
    guide_step_id: GuideStepId
    xml: str = Field(min_length=1, max_length=2_000_000)
    previous_issues: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=50)


class GuideMessage(ApiSchema):
    tone: Literal["attention", "note"]
    text: str
    issue_key: str


class GuideResult(ApiSchema):
    verdict: Literal["done", "progress", "attention", "unclear"]
    met: int
    expected: int
    message: GuideMessage | None
    cell_ids: list[str]
    offer_hint: bool


class GuideCheckState(ApiSchema):
    id: str
    state: Literal["running", "succeeded", "failed"]
    result: GuideResult | None = None
