"""Authenticated endpoints for learning-path templates and personal runs."""

from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Query
from fastapi.responses import Response
from modeling_api.routes.deps import CurrentBearer, CurrentUser, Skip, Limit
from modeling_api.schemas.learning_paths import (
    SaveTemplate,
    PathTemplate,
    PathRun,
    StartedStep,
    CompleteStep,
    PathModelContext,
    PulsePoll,
    PulsePollResult,
    CreateHelpRequest,
    HelpRequest,
    HelpMarkings,
    PathProgressSummary,
    PathProgressDetail,
    ExportPathProgress,
)
from modeling_api.schemas.common import Page
from modeling_api.schemas.guides import GuideCheckState, GuideStepAction, GuideStepId, StartGuideCheck
from modeling_api.schemas.survey_sessions import SurveySessionInput, SurveySessionView
from modeling_api.schemas.challenges import StartStep
from modeling_api.services import learning_paths as service, guides, pulse_surveys, help_requests
from modeling_api.db.help_questionnaires import HELP_SURVEY_IDS
from modeling_api.services import learning_path_progress

router = APIRouter(tags=["Learning paths"])


@router.get("/learning-path-progress-access")
async def progress_access(user: CurrentUser):
    return {"canView": learning_path_progress.can_view_progress(user)}


@router.get("/learning-path-progress", response_model=Page[PathProgressSummary])
async def progress(
    user: CurrentUser,
    token: CurrentBearer,
    skip: Skip = 0,
    limit: Limit = 100,
    template_id: UUID | None = Query(default=None, alias="templateId"),
    include_staff: bool = Query(default=True, alias="includeStaff", description="Include runs of administrators and moderators."),
):
    return await learning_path_progress.list_progress(user, skip, limit, token=token, template_id=template_id, include_staff=include_staff)


@router.get("/learning-path-progress/{run_id}", response_model=PathProgressDetail)
async def progress_detail(run_id: UUID, user: CurrentUser, token: CurrentBearer):
    return await learning_path_progress.get_progress(run_id, user, token=token)


@router.post("/learning-path-progress.csv", response_class=Response)
async def export_progress(body: ExportPathProgress, user: CurrentUser, token: CurrentBearer):
    content = await learning_path_progress.export_progress_csv(user, body.run_ids, token=token)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="learning-path-progress.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/learning-path-help-blueprint")
async def help_blueprint(user: CurrentUser):
    service.require_admin(user)
    from modeling_api.services.help_questionnaire import blueprint

    return blueprint()


@router.get("/learning-path-help-defaults", response_model=dict[str, UUID])
async def help_defaults(user: CurrentUser):
    service.require_admin(user)
    return HELP_SURVEY_IDS


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/help-requests",
    response_model=HelpRequest,
    status_code=201,
)
async def request_help(run_id: UUID, step_id: UUID, body: CreateHelpRequest, user: CurrentUser):
    return await help_requests.create(run_id, step_id, body, user)


@router.get("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/active", response_model=HelpRequest | None)
async def active_help(run_id: UUID, step_id: UUID, user: CurrentUser):
    return await help_requests.active(run_id, step_id, user)


@router.get("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}", response_model=HelpRequest)
async def get_help(run_id: UUID, step_id: UUID, request_id: UUID, user: CurrentUser):
    return await help_requests.get(run_id, step_id, request_id, user)


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/cancel", response_model=HelpRequest)
async def cancel_help(run_id: UUID, step_id: UUID, request_id: UUID, user: CurrentUser):
    return await help_requests.cancel(run_id, step_id, request_id, user)


@router.put("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/markings", response_model=HelpRequest)
async def help_markings(run_id: UUID, step_id: UUID, request_id: UUID, body: HelpMarkings, user: CurrentUser):
    return await help_requests.save_markings(run_id, step_id, request_id, body, user)


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/markings/reopen", response_model=HelpRequest)
async def reopen_help_markings(run_id: UUID, step_id: UUID, request_id: UUID, user: CurrentUser):
    return await help_requests.reopen_markings(run_id, step_id, request_id, user)


HelpSurveyPhase = Literal["topic", "reflection", "action"]


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/surveys/{phase}/open", response_model=SurveySessionView)
async def open_help_survey(run_id: UUID, step_id: UUID, request_id: UUID, phase: HelpSurveyPhase, user: CurrentUser):
    return await help_requests.open_survey(run_id, step_id, request_id, phase, user)


@router.put("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/surveys/{phase}/draft")
async def draft_help_survey(run_id: UUID, step_id: UUID, request_id: UUID, phase: HelpSurveyPhase, body: SurveySessionInput, user: CurrentUser):
    return await help_requests.save_survey(run_id, step_id, request_id, phase, body, user, "draft")


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/help-requests/{request_id}/surveys/{phase}/submit")
async def submit_help_survey(run_id: UUID, step_id: UUID, request_id: UUID, phase: HelpSurveyPhase, body: SurveySessionInput, user: CurrentUser):
    return await help_requests.save_survey(run_id, step_id, request_id, phase, body, user, "submit")


@router.get(
    "/learning-path-runs/by-model/{model_id}/context",
    response_model=PathModelContext | None,
)
async def model_context(model_id: UUID, user: CurrentUser):
    return await service.get_model_context(model_id, user)


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/challenge/stop",
    response_model=PathModelContext,
)
async def stop_challenge(run_id: UUID, step_id: UUID, user: CurrentUser):
    return await service.stop_time_challenge(run_id, step_id, user)


@router.get("/learning-path-templates", response_model=Page[PathTemplate])
async def templates(user: CurrentUser, skip: Skip = 0, limit: Limit = 100):
    return await service.list_templates(user, skip, limit)


@router.post("/learning-path-templates", status_code=201, response_model=PathTemplate)
async def create(body: SaveTemplate, user: CurrentUser):
    return await service.save_template(body, user)


@router.get("/learning-path-templates/{template_id}", response_model=PathTemplate)
async def template(template_id: UUID, user: CurrentUser):
    return await service.get_template(template_id, user)


@router.put("/learning-path-templates/{template_id}", response_model=PathTemplate)
async def save(template_id: UUID, body: SaveTemplate, user: CurrentUser):
    return await service.save_template(body, user, template_id)


@router.post("/learning-path-templates/{template_id}/runs", response_model=PathRun)
async def start(template_id: UUID, user: CurrentUser):
    return await service.start_run(template_id, user)


@router.get("/learning-path-runs", response_model=Page[PathRun])
async def runs(user: CurrentUser, skip: Skip = 0, limit: Limit = 100):
    return await service.list_runs(user, skip, limit)


@router.get("/learning-path-runs/{run_id}", response_model=PathRun)
async def run(run_id: UUID, user: CurrentUser):
    return await service.get_run(run_id, user)


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/start", response_model=StartedStep
)
async def start_step(
    run_id: UUID, step_id: UUID, user: CurrentUser, body: StartStep | None = None
):
    return await service.start_step(run_id, step_id, user, body)


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/resume",
    response_model=PathModelContext,
)
async def resume_step(run_id: UUID, step_id: UUID, user: CurrentUser):
    return await service.resume_step(run_id, step_id, user)


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/complete", response_model=PathRun
)
async def complete_step(run_id: UUID, step_id: UUID, user: CurrentUser, body: CompleteStep | None = None):
    return await service.complete_step(run_id, step_id, user, body)


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/guide/steps/{guide_step_id}", response_model=PathModelContext)
async def guide_step_action(run_id: UUID, step_id: UUID, guide_step_id: GuideStepId, body: GuideStepAction, user: CurrentUser):
    return await guides.act(run_id, step_id, guide_step_id, body.action, user)


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/guide/checks", status_code=202, response_model=GuideCheckState)
async def start_guide_check(run_id: UUID, step_id: UUID, body: StartGuideCheck, user: CurrentUser):
    return await guides.start_check(run_id, step_id, body, user)


@router.get("/learning-path-runs/{run_id}/steps/{step_id}/guide/checks/{check_id}", response_model=GuideCheckState)
async def guide_check(run_id: UUID, step_id: UUID, check_id: str, user: CurrentUser):
    return await guides.get_check(run_id, step_id, check_id, user)


@router.post(
    "/learning-path-runs/{run_id}/steps/{step_id}/survey/open",
    response_model=SurveySessionView,
)
async def open_survey(
    run_id: UUID,
    step_id: UUID,
    user: CurrentUser,
    phase: Literal["before", "after"] | None = None,
):
    return await service.open_survey(run_id, step_id, user, phase)


@router.get(
    "/learning-path-runs/{run_id}/steps/{step_id}/survey/answers",
    response_model=SurveySessionView,
)
async def survey_answers(
    run_id: UUID,
    step_id: UUID,
    user: CurrentUser,
    phase: Literal["before", "after"] | None = None,
):
    return await service.survey_answers(run_id, step_id, user, phase)


@router.put("/learning-path-runs/{run_id}/steps/{step_id}/survey/draft")
async def draft_survey(
    run_id: UUID,
    step_id: UUID,
    body: SurveySessionInput,
    user: CurrentUser,
    phase: str | None = None,
):
    return await service.save_survey_session(
        run_id, step_id, body, user, "draft", phase
    )


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/survey/submit")
async def submit_survey(
    run_id: UUID,
    step_id: UUID,
    body: SurveySessionInput,
    user: CurrentUser,
    phase: str | None = None,
):
    return await service.save_survey_session(
        run_id, step_id, body, user, "submit", phase
    )


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/survey/skip")
async def skip_survey(
    run_id: UUID,
    step_id: UUID,
    body: SurveySessionInput,
    user: CurrentUser,
    phase: Literal["before", "after"] | None = None,
):
    return await service.save_survey_session(run_id, step_id, body, user, "skip", phase)


@router.post("/learning-path-runs/{run_id}/steps/{step_id}/pulse/poll", response_model=PulsePollResult)
async def poll_pulse(run_id: UUID, step_id: UUID, body: PulsePoll, user: CurrentUser):
    return await pulse_surveys.poll(run_id, step_id, body, user)


@router.post("/learning-path-runs/{run_id}/pulse/{offer_id}/open", response_model=SurveySessionView)
async def open_pulse(run_id: UUID, offer_id: UUID, user: CurrentUser):
    return await pulse_surveys.open_offer(run_id, offer_id, user)


@router.post("/learning-path-runs/{run_id}/pulse/{offer_id}/dismiss")
async def dismiss_pulse(run_id: UUID, offer_id: UUID, user: CurrentUser):
    return await pulse_surveys.dismiss(run_id, offer_id, user)


@router.post("/learning-path-runs/{run_id}/pulse/{offer_id}/expire")
async def expire_pulse(run_id: UUID, offer_id: UUID, user: CurrentUser):
    return await pulse_surveys.expire(run_id, offer_id, user)
