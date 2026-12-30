"""Mutable learning-path configuration and personal runs."""

from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, model_validator

from modeling_api.schemas.common import (
    ApiSchema,
    Name,
    TaskVersionReference,
)
from modeling_api.schemas.challenges import ChallengeConfig, ChallengeAttempt
from modeling_api.schemas.guides import GuideContext, GuideStepId


class UnlockCondition(ApiSchema):
    type: Literal["completed", "score", "at", "after"]
    step_id: UUID | None = None
    value: float | None = Field(default=None, ge=0, le=100)
    at: AwareDatetime | None = None
    timezone: str = "Europe/Berlin"
    seconds: int | None = Field(default=None, ge=0, le=315360000)

    @model_validator(mode="after")
    def valid_condition(self):
        try:
            ZoneInfo(self.timezone)
        except (KeyError, ValueError) as exc:
            raise ValueError("Unknown timezone.") from exc
        if self.type == "score":
            raise ValueError("Score conditions are not available yet.")
        if self.type in ("completed", "score") and self.step_id is None:
            raise ValueError("A source step is required.")
        if self.type == "score" and self.value is None:
            raise ValueError("A minimum percentage is required.")
        if self.type == "at" and self.at is None:
            raise ValueError("A timestamp with timezone is required.")
        if self.type == "after" and self.seconds is None:
            raise ValueError("A delay is required.")
        return self


class UnlockRule(ApiSchema):
    # sequence: every earlier, active, non-optional step must be completed.
    mode: Literal["sequence", "all", "any"] = "sequence"
    conditions: list[UnlockCondition] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def sequence_has_no_conditions(self):
        if self.mode == "sequence" and self.conditions:
            raise ValueError("Sequential unlocking takes no explicit conditions.")
        return self


ScoreScope = Literal["overall", "eachCategory"]


class CategoryMinimum(ApiSchema):
    """Minimum for one recognition category, matched by its displayed label (e.g. "Attribute")."""

    label: str = Field(min_length=1, max_length=200)
    minimum_percent: float = Field(ge=0, le=100, allow_inf_nan=False)


class TaskHelpFeedbackConfig(ApiSchema):
    check_limit: int | None = Field(default=None, ge=0, le=100)
    clarify_limit: int | None = Field(default=None, ge=0, le=100)
    next_step_limit: int | None = Field(default=None, ge=0, le=100)
    example_limit: int | None = Field(default=2, ge=0, le=100)
    solution_limit: int | None = Field(default=1, ge=0, le=100)


class LearningPathStep(ApiSchema):
    id: UUID
    title: Name
    type: Literal["task", "survey"] = "task"
    task_version: TaskVersionReference | None = None
    task_variant_id: GuideStepId | None = Field(default=None, description="Null assigns the complete task.")
    survey_id: UUID | None = None
    before_survey_id: UUID | None = None
    after_survey_id: UUID | None = None
    required: bool = True
    unlock: UnlockRule = Field(default_factory=UnlockRule)
    challenge: ChallengeConfig | None = None
    minimum_score_percent: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    score_scope: ScoreScope = "overall"
    category_minimums: list[CategoryMinimum] = Field(default_factory=list, max_length=50)
    help_feedback: TaskHelpFeedbackConfig | None = None

    @model_validator(mode="after")
    def valid_activity(self):
        if self.type == "task":
            if not self.task_version or self.survey_id or not self.required:
                raise ValueError("Tasks require a task release and must be required.")
            if self.minimum_score_percent is None and (self.score_scope != "overall" or self.category_minimums):
                raise ValueError("Category minimums require a minimum evaluation score.")
            if len({row.label for row in self.category_minimums}) != len(self.category_minimums):
                raise ValueError("Each category may only have one minimum.")
        elif (
            not self.survey_id
            or self.task_version
            or self.task_variant_id
            or self.challenge
            or self.before_survey_id
            or self.after_survey_id
            or self.minimum_score_percent is not None
            or self.category_minimums
            or self.help_feedback is not None
        ):
            raise ValueError(
                "Questionnaires require a survey and cannot have task settings."
            )
        return self


class PulseSurveyConfig(ApiSchema):
    enabled: bool = False
    survey_ids: list[UUID] = Field(default_factory=list, max_length=100)
    min_gap_seconds: int = Field(default=600, ge=1, le=86400)
    max_gap_seconds: int | None = Field(default=1800, ge=1, le=86400)
    max_per_session: int = Field(default=3, ge=1, le=100)
    max_per_task: int | None = Field(default=None, ge=1, le=1000)
    min_active_seconds: int = Field(default=120, ge=0, le=86400)
    exclude_step_ids: list[UUID] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def valid_pulse(self):
        if self.enabled and not self.survey_ids:
            raise ValueError("Enabled pulse surveys require a questionnaire pool.")
        if len(set(self.survey_ids)) != len(self.survey_ids):
            raise ValueError("Pulse questionnaire IDs must be unique.")
        if self.max_gap_seconds is not None and self.max_gap_seconds < self.min_gap_seconds:
            raise ValueError("Maximum pulse gap must be at least the minimum gap.")
        return self


class PulsePoll(ApiSchema):
    session_key: UUID
    active_seconds_delta: int = Field(default=0, ge=0, le=30)


class PulseOffer(ApiSchema):
    id: UUID
    survey_id: UUID


class PulsePollResult(ApiSchema):
    offer: PulseOffer | None = None
    next_poll_seconds: int = Field(default=30, ge=1, le=30)


class HelpChoice(ApiSchema):
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,79}$")
    text: Name


class HelpQuestionEdit(ApiSchema):
    title: Name
    choices: list[HelpChoice] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def unique_choices(self):
        if len({c.id for c in self.choices}) != len(self.choices):
            raise ValueError("Answer identifiers must be unique.")
        if len({c.text.strip().casefold() for c in self.choices}) != len(self.choices):
            raise ValueError("Answer labels must be unique.")
        return self


class HelpRequestConfig(ApiSchema):
    enabled: bool = False
    topic_survey_id: UUID | None = None
    reflection_survey_id: UUID | None = None
    action_survey_id: UUID | None = None
    topic_question: str = Field(default="problem_area", pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,79}$")
    marking_answer: Name = "Aufgabenstellung/Modell"
    action_question: str = Field(default="next_action", pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,79}$")
    marking_enabled: bool = True
    marking_required: bool = False
    question_edits: dict[Literal["stuck_duration", "support_need", "next_action"], HelpQuestionEdit] = Field(default_factory=dict)

    @model_validator(mode="after")
    def keep_feedback_choices(self):
        edit = self.question_edits.get("support_need")
        if edit and not {f"support_need_{index}" for index in range(1, 7)} <= {choice.id for choice in edit.choices}:
            raise ValueError("The six base answers of 'support_need' select the automatic feedback; rename them instead of removing them.")
        return self


class HelpRequestRuntimeConfig(HelpRequestConfig, TaskHelpFeedbackConfig):
    """Path questionnaire settings combined with the current task's feedback limits."""


class CreateHelpRequest(ApiSchema):
    request_id: UUID
    model_version_id: UUID


class HelpTextRange(ApiSchema):
    start: int = Field(ge=0, le=1000000)
    end: int = Field(ge=1, le=1000000)
    text: str = Field(min_length=1, max_length=20000)

    @model_validator(mode="after")
    def ordered_range(self):
        if self.end <= self.start or not self.text.strip():
            raise ValueError("Select a non-empty text range.")
        return self


class HelpMarkings(ApiSchema):
    cell_ids: list[str] = Field(default_factory=list, max_length=200)
    task_text_ranges: list[HelpTextRange] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_markings(self):
        if len(set(self.cell_ids)) != len(self.cell_ids) or any(not i or len(i) > 256 for i in self.cell_ids):
            raise ValueError("Model element references must be unique and bounded.")
        return self


class HelpRequest(ApiSchema):
    id: UUID
    run_id: UUID
    step_id: UUID
    model_id: UUID
    model_version_id: UUID
    created_at: datetime
    flow_version: Literal[1, 2] = 1
    stage: Literal["topic", "marking", "reflection", "action", "completed", "cancelled"] = "completed"
    survey_ids: dict[str, UUID] = Field(default_factory=dict)
    markings: HelpMarkings | None = None
    next_action: str | None = None
    next_action_id: str | None = None
    survey_session_id: UUID | None = None
    marking_required: bool = True
    marking_purpose: Literal["problem", "feedback"] = "problem"
    support_kind: str | None = None
    evaluation_id: UUID | None = None


class SaveTemplate(ApiSchema):
    name: Name
    description: str = Field(default="", max_length=5000)
    published: bool = False
    archived: bool = False
    visibility: Literal["published", "unlisted", "hidden"] | None = None
    steps: list[LearningPathStep] = Field(default_factory=list, max_length=200)
    revision: int = Field(default=0, ge=0)
    pulse_surveys: PulseSurveyConfig = Field(default_factory=PulseSurveyConfig)
    help_requests: HelpRequestConfig = Field(default_factory=HelpRequestConfig)

    @model_validator(mode="after")
    def valid_graph(self):
        # Older clients may continue sending the two legacy flags.
        if self.visibility is None:
            self.visibility = "unlisted" if self.archived else "published" if self.published else "hidden"
        self.published = self.visibility == "published"
        self.archived = self.visibility == "unlisted"
        ids = {step.id for step in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError("Step IDs must be unique.")
        task_ids = {step.id for step in self.steps if step.type == "task"}
        if not set(self.pulse_surveys.exclude_step_ids) <= task_ids:
            raise ValueError("Pulse exclusions must reference existing task steps.")
        graph = {
            step.id: {c.step_id for c in step.unlock.conditions if c.step_id}
            for step in self.steps
        }
        by_id = {step.id: step for step in self.steps}
        for index, step in enumerate(self.steps):
            if step.unlock.mode == "sequence":
                # Implicit edges: a sequential step waits for every earlier required step.
                graph[step.id] |= {
                    earlier.id
                    for earlier in self.steps[:index]
                    if earlier.type == "task" or earlier.required
                }
        for step in self.steps:
            for condition in step.unlock.conditions:
                source = by_id.get(condition.step_id)
                if source and source.type == "survey":
                    if not source.required:
                        raise ValueError(
                            "Optional questionnaires cannot be prerequisites."
                        )
                    if condition.type == "score":
                        raise ValueError("Questionnaires have no task score.")
        visited, active = set(), set()

        def visit(node):
            if node not in ids:
                raise ValueError("A rule references a missing step.")
            if node in active:
                raise ValueError("Unlock rules must not contain cycles.")
            if node in visited:
                return
            active.add(node)
            for child in graph[node]:
                visit(child)
            active.remove(node)
            visited.add(node)

        for node in ids:
            visit(node)
        if self.published and not self.steps:
            raise ValueError("A published path requires at least one step.")
        return self


class PathTemplate(SaveTemplate):
    id: UUID
    owner_id: str
    created_at: datetime
    updated_at: datetime
    retired_step_ids: list[UUID] = Field(default_factory=list)


class TaskSurveyProgress(ApiSchema):
    survey_id: UUID
    completed: bool = False


class StepRun(LearningPathStep):
    status: Literal["locked", "available", "in_progress", "completed", "skipped"]
    model_id: UUID | None = None
    completed_at: datetime | None = None
    reasons: list[str] = Field(default_factory=list)
    available_at: datetime | None = None
    answered_surveys: list[Literal["step", "before", "after"]] = Field(default_factory=list)


class PathRun(ApiSchema):
    id: UUID
    owner_id: str
    template_id: UUID
    template_revision: int
    created_at: datetime
    first_finished_at: datetime | None = None
    name: str
    description: str
    steps: list[StepRun]
    completed: int
    coins: int = Field(default=0, ge=0)
    total: int
    progress: int
    skipped: int = 0
    finished: bool = False


class StartedStep(ApiSchema):
    model_id: UUID


class CompleteStep(ApiSchema):
    evaluation_id: UUID | None = None


class PathProgressStage(ApiSchema):
    id: UUID
    title: str
    status: Literal["locked", "available", "in_progress", "completed", "skipped"]


class PathProgressSummary(ApiSchema):
    id: UUID
    template_id: UUID
    learner_id: str
    learner_name: str
    name: str
    status: Literal["not_started", "in_progress", "completed"]
    completed: int
    skipped: int
    total: int
    completed_tasks: int
    total_tasks: int
    progress: int
    created_at: datetime
    last_activity_at: datetime
    first_finished_at: datetime | None = None
    step_progress: list[PathProgressStage] = Field(default_factory=list)


class ExportPathProgress(ApiSchema):
    run_ids: list[UUID]


class PathProgressStep(ApiSchema):
    id: UUID
    title: str
    type: Literal["task", "survey"]
    status: Literal["locked", "available", "in_progress", "completed", "skipped"]
    archived: bool
    opened_at: datetime | None = None
    completed_at: datetime | None = None
    available_at: datetime | None = None
    reasons: list[str]


class PathProgressDetail(PathProgressSummary):
    description: str
    template_revision: int
    steps: list[PathProgressStep]


class PathModelContext(ApiSchema):
    """Read view of the current template, personal state and model binding."""

    id: UUID
    run_id: UUID
    step_id: UUID
    model_id: UUID
    coins: int = Field(default=0, ge=0)
    title: Name
    task_version: TaskVersionReference
    guide: GuideContext | None = None
    started_at: datetime
    completed_at: datetime | None = None
    challenge: ChallengeAttempt | None = None
    removed: bool = False
    template_revision: int
    completion_requested: bool = False
    before_survey: TaskSurveyProgress | None = None
    after_survey: TaskSurveyProgress | None = None
    help_requests: HelpRequestRuntimeConfig = Field(default_factory=HelpRequestRuntimeConfig)
    help_usage: dict[str, dict[str, int | None]] = Field(default_factory=dict)
    minimum_score_percent: float | None = Field(default=None, ge=0, le=100)
    score_scope: ScoreScope = "overall"
    category_minimums: list[CategoryMinimum] = Field(default_factory=list)
