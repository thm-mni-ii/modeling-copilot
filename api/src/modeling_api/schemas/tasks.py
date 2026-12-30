"""Schemas for shared tasks and their immutable versions."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from modeling_api.schemas.common import (
    ApiSchema,
    Identity,
    JsonObject,
    ModelVersionReference,
    Name,
    TaskVersionReference,
    VersionInfo,
    VersionKind,
)
from modeling_api.schemas.guides import GuideStepId, StartGuideCheck, TaskVariant, TaskVariantView
from modeling_api.schemas.models import WorkspaceLanguageReference

AutonomyMode = Literal["free", "informative", "validating", "preventive"]
TaskVisibility = Literal["private", "published"]


class Task(Identity):
    """Task identity and publication metadata."""

    name: Name
    parent: TaskVersionReference | None = Field(
        default=None,
        description="Task version from which this task was branched.",
    )
    latest_version_id: UUID | None = Field(description="Latest checkpoint or release identifier.")
    latest_release_id: UUID | None = Field(
        default=None,
        description="Latest released task version available to model authors.",
    )
    latest_release_created_by: str | None = Field(
        default=None,
        description="User identifier of the latest release author.",
    )
    visibility: TaskVisibility = Field(
        default="private",
        description=(
            "Whether the task is listed publicly; private tasks may still be shared "
            "through learning paths."
        ),
    )
    archived_at: datetime | None = Field(
        default=None,
        description="UTC archive timestamp, or null for active tasks.",
    )


class CreateTask(ApiSchema):
    """Create an empty task or branch from an existing task version."""

    name: Name
    parent: TaskVersionReference | None = Field(
        default=None,
        description="Optional task version copied into the new task as its first checkpoint.",
    )


class UpdateTask(ApiSchema):
    """Update mutable task metadata."""

    name: Name | None = Field(default=None, description="New task name.")
    archived: bool | None = Field(default=None, description="Archive or restore the task.")
    visibility: TaskVisibility | None = Field(
        default=None, description="New catalog visibility."
    )

    @model_validator(mode="after")
    def has_change(self) -> "UpdateTask":
        if not self.model_fields_set:
            raise ValueError("At least one task property must be supplied.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name must not be null.")
        if "archived" in self.model_fields_set and self.archived is None:
            raise ValueError("archived must be true or false.")
        if "visibility" in self.model_fields_set and self.visibility is None:
            raise ValueError("visibility must not be null.")
        return self


class TaskData(ApiSchema):
    """Versioned task content and modeling constraints."""

    content_html: str = Field(
        max_length=2_000_000,
        description="Task text serialized as Tiptap-compatible HTML.",
    )
    content_document: JsonObject | None = Field(default=None, description="Canonical task document supplied by the server.")
    autonomy_mode: AutonomyMode = Field(
        default="free",
        description="Modeling assistance mode enforced for models created from the task.",
    )
    connection_preview_allowed: bool = Field(
        default=False,
        description="Whether participants may enable Connection Preview for this task.",
    )
    sample_solutions: list[ModelVersionReference] = Field(
        default_factory=list,
        max_length=32,
        description="Released model versions exposed as sample solutions.",
    )
    evaluation_workflows: list[str] = Field(
        default_factory=list,
        max_length=32,
        description="Dagu workflow names enabled by an administrator for this task version.",
    )
    variants: list[TaskVariant] = Field(
        default_factory=list,
        max_length=50,
        description="Ways to work on this task in a learning path. Non-administrators receive none.",
    )

    @model_validator(mode="after")
    def variants_fit(self) -> "TaskData":
        if len({variant.id for variant in self.variants}) != len(self.variants):
            raise ValueError("Variant ids must be unique.")
        # A task version is one MongoDB document of at most 16 MB.
        if sum(len(variant.reference_xml) + len(variant.start_model.xml if variant.start_model else "")
               + len(variant.content_html or "") for variant in self.variants) > 8_000_000:
            raise ValueError("The variants of a task are too large.")
        return self


class TaskRollout(ApiSchema):
    """What publishing means for work that has already begun; everything else is for new starters only."""

    text: Literal["new", "offer", "enforce"] = Field(
        default="new", description="offer: learners see the changed text and decide; enforce: they get it when they next open the model.",
    )
    evaluation: Literal["new", "all"] = Field(
        default="new", description="Whether begun work is evaluated with the new sample solutions and workflow.",
    )


class TaskVersionInfo(VersionInfo):
    """Task-version metadata returned by version lists."""

    task_id: UUID = Field(description="Task identity owning this version.")
    kind: VersionKind = "release"
    release_name: Name | None = Field(
        default=None,
        description="Optional display name for releases.",
    )
    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional release notes.",
    )
    workspace_languages: list[WorkspaceLanguageReference] = Field(
        default_factory=list,
        max_length=32,
        description="Modeling-language versions required by this task version.",
    )
    default_variant_id: GuideStepId | None = Field(
        default=None,
        description="Variant learners work on where none is named. Only releases from before the variants have one: "
                    "their catalog models, copies and rooms keep the text they always had.",
    )
    rollout: TaskRollout | None = Field(default=None, description="How a release treated work that had already begun.")
    derived_from: UUID | None = Field(
        default=None,
        description="Set on states composed for begun work: the release whose languages, start models and steps they keep.",
    )


class TaskVersion(TaskVersionInfo):
    """Complete immutable task version."""

    data: TaskData = Field(description="Versioned task content and modeling constraints.")
    evaluation_available: bool = Field(
        default=False,
        description="Whether a sample solution is configured. Non-administrators receive no sample-solution references.",
    )
    variant: TaskVariantView | None = Field(
        default=None, description="The requested variant; the task text is already its own.",
    )


class CreateTaskVersion(ApiSchema):
    """Create the next checkpoint or release of a task."""

    base_version_id: UUID | None = Field(
        description="Current latest version identifier, or null for the first version."
    )
    kind: VersionKind = "checkpoint"
    release_name: Name | None = Field(
        default=None,
        description="Optional for releases and omitted for checkpoints.",
    )
    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional release notes.",
    )
    workspace_languages: list[WorkspaceLanguageReference] = Field(
        default_factory=list,
        max_length=32,
        description="Modeling-language versions required by the task.",
    )
    data: TaskData = Field(description="Versioned task content and modeling constraints.")
    rollout: TaskRollout | None = Field(
        default=None, description="Releases only. Omitted, work that has already begun stays as it is.",
    )

    @model_validator(mode="after")
    def valid_release_name(self) -> "CreateTaskVersion":
        if self.kind == "checkpoint" and self.rollout is not None:
            raise ValueError("rollout is only allowed for releases.")
        if self.kind == "checkpoint" and self.release_name is not None:
            raise ValueError("releaseName is only allowed for releases.")
        return self


class BlockedChange(ApiSchema):
    models: int
    reason: str


class PublishPart(ApiSchema):
    """One kind of change that begun work can take over."""

    changed: bool
    affected: int = Field(description="Begun models that can receive the change.")
    blocked: list[BlockedChange] = Field(description="Begun models that cannot receive it, with the reason.")


class ChangedText(ApiSchema):
    name: str | None = Field(description="Variant with its own text; null for the complete task.")
    before: str
    after: str


class PublishPreview(ApiSchema):
    """Consequences of publishing the submitted task content, computed before anything is stored."""

    started: int = Field(description="Models learners have begun and not completed.")
    stations: list[str] = Field(description="Learning-path stations whose new starters receive the content.")
    text: PublishPart
    evaluation: PublishPart
    new_starters_only: list[str] = Field(description="Changes begun work never receives, each with its reason.")
    texts: list[ChangedText]
    hints: list[str]
    problems: list[str] = Field(description="What prevents publishing.")


class TaskUsage(ApiSchema):
    version_id: UUID
    models: int = Field(description="Begun models whose languages, start model and steps come from this release.")
    updated: int = Field(description="Those of them that have since received a changed text or evaluation.")


class StartDraftGuideCheck(StartGuideCheck):
    """Check one guided step of a task version that does not have to be saved."""

    variant_id: GuideStepId
    workspace_languages: list[WorkspaceLanguageReference] = Field(min_length=1, max_length=32)
    data: TaskData
