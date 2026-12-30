"""Tour registry and per-learner tour progress/events."""

from dataclasses import dataclass

from modeling_api.core.errors import ApiError, not_found
from modeling_api.db.client import db
from modeling_api.db.store import utcnow


@dataclass(frozen=True)
class Tour:
    id: str
    title: str
    # Bump when changed tour content should appear as new for every learner.
    version: int
    steps: tuple[tuple[str, str], ...]  # ordered (step id, English title)


# Step order and ids must match the steps in web/src/tours/learningPath.ts, tasks.ts, sharing.ts, groups.ts and collabAdmin.ts.
TOURS = {
    tour.id: tour
    for tour in (
        Tour("help-feedback", "Automatic feedback tour", 1, (
            ("intro", "Introduction to the help functions"),
            ("request-help", "Request help"),
            ("describe-problem", "Describe the problem"),
            ("load-questionnaire", "Load the questionnaire"),
            ("estimate-duration", "Estimate how long you are stuck"),
            ("choose-support", "Choose support"),
            ("confirm-support", "Confirm the choice"),
            ("mark-problem", "Mark the problem area"),
            ("choose-action", "Choose automatic check"),
            ("start-check", "Start the check"),
            ("choose-source", "Choose the help source"),
        )),
        Tour("tasks-overview", "Tasks: overview", 1, (
            ("welcome", "Welcome"),
            ("sidebar", "Task list"),
            ("views", "Views"),
            ("owners", "Owner colors"),
            ("editor", "Task editor"),
            ("new-task", "New task"),
            ("learn-more", "Hint dots and tour plan"),
        )),
        Tour("tasks-static", "Tasks: first static task", 1, (
            ("new", "Click New task"),
            ("name", "Name and create"),
            ("language", "Choose a language"),
            ("solution", "Sample solution"),
            ("write", "Write the text"),
            ("format", "Format the text"),
            ("link", "Link text to the model"),
            ("save", "Save a checkpoint"),
            ("release", "Release and publish"),
        )),
        Tour("tasks-guided", "Tasks: first guided task", 2, (
            ("new", "Click New task"),
            ("name", "Name and create"),
            ("language", "Choose a language"),
            ("variants", "Open the variants"),
            ("open", "Create a variant"),
            ("add-step", "Add the first step"),
            ("look-around", "Look around"),
            ("bubble", "Write the speech bubble"),
            ("draw", "Draw the expected model"),
            ("second-step", "Add a second step"),
            ("second-draw", "Extend the model"),
            ("save", "Save a checkpoint"),
            ("back", "Back to the task"),
        )),
        Tour("tasks-variants", "Tasks: variants with given parts", 1, (
            ("solution", "One complete solution"),
            ("list", "Compare the variants"),
            ("new", "Start from a template"),
            ("about", "Goal and text"),
            ("start", "Start model"),
            ("work", "What is left to do"),
            ("protect", "Protect given parts"),
            ("use", "Use in a learning path"),
        )),
        Tour("tasks-guided-advanced", "Tasks: guided steps in depth", 2, (
            ("manage", "Manage steps"),
            ("texts", "Bubble, hint and praise"),
            ("tone", "Kind of message"),
            ("continue", "When learners continue"),
            ("expected", "Expected drawing"),
            ("feedback", "Name mistakes or not"),
            ("syntax", "Syntax check"),
            ("canvas", "Canvas and later steps"),
            ("preview", "Pirate preview"),
            ("keep", "Save and release"),
        )),
        Tour("share-overview", "Sharing: overview", 1, (
            ("collab-tab", "Collab tab"),
            ("status", "Sharing status"),
            ("share", "Share button"),
            ("tours", "Collab tours"),
        )),
        Tour("share-start", "Sharing: share a model", 1, (
            ("open", "Click Share"),
            ("visitors", "Visitor rights"),
            ("history", "Share history"),
            ("share", "Share it"),
        )),
        Tour("share-host", "Sharing: while you share", 2, (
            ("mode", "Sharing bar"),
            ("mode-buttons", "Quick switches"),
            ("code", "Join code"),
            ("link", "Copy the link"),
            ("settings", "Settings"),
            ("people", "People"),
            ("log", "Event log"),
            ("quit", "Quit sharing"),
        )),
        Tour("share-visit", "Sharing: as a visitor", 1, (
            ("mode", "Sharing bar"),
            ("rights", "Your rights"),
            ("people", "People"),
            ("leave", "Leave sharing"),
        )),
        Tour("share-present", "Sharing: presenting", 1, (
            ("presenting", "Presentation mode"),
            ("rights", "Rights stay the same"),
            ("stop", "Stop presenting"),
        )),
        Tour("group-room", "Group work: group room", 1, (
            ("mode", "Group model"),
            ("rights", "Everyone may edit"),
            ("authors", "Show authors"),
            ("room", "Group room"),
            ("people", "People"),
            ("log", "Event log"),
        )),
        Tour("group-models", "Group work: group models", 1, (
            ("room", "Group room card"),
            ("models", "Models of the room"),
            ("open", "Open a model"),
        )),
        Tour("group-work-overview", "Group work tab: overview", 4, (
            ("search", "Search"),
            ("info", "Rules in short"),
            ("new", "New course"),
            ("select", "Several groups at once"),
            ("import", "Import CSV"),
            ("archive", "Archive"),
            ("rooms", "Courses"),
        )),
        Tour("group-work-import", "Group work tab: import", 2, (
            ("course", "Course"),
            ("file", "Participant list"),
            ("example", "Example CSV"),
            ("after", "After loading"),
        )),
        Tour("group-work-groups", "Group work tab: groups after the import", 4, (
            ("course", "A course"),
            ("rename", "Rename"),
            ("newgroup", "Add a group"),
            ("task", "A task for one group"),
            ("member", "A person for one group"),
            ("remove", "Remove again"),
        )),
        Tour("group-work-archive", "Group work tab: archive", 1, (
            ("kinds", "What was archived"),
            ("courses", "Archived courses"),
            ("course", "Restore a course"),
            ("entries", "Single entries"),
            ("back", "Back to the courses"),
        )),
        Tour("collab-settings", "Collab settings tab: overview", 1, (
            ("about", "Applies to all"),
            ("tabs", "Areas"),
            ("card", "Area card"),
            ("advanced", "Advanced settings"),
            ("reset", "Reset to defaults"),
            ("filter", "All or changed"),
            ("save", "Save all"),
        )),
    )
}


def get_tour(tour_id):
    tour = TOURS.get(tour_id)
    if not tour:
        raise not_found()
    return tour


async def get_progress(user, tour):
    filters = {"userId": user.id, "tourId": tour.id, "tourVersion": tour.version}
    completed = await db.tour_events.find_one({**filters, "event": "completed"}, {"_id": 1})
    skipped = await db.tour_events.find_one({**filters, "event": "skipped"}, {"_id": 1})
    return {"completed": completed is not None, "skipped": skipped is not None and completed is None}


async def record_event(user, tour, body):
    step_ids = {step_id for step_id, _ in tour.steps}
    if body.step_id is not None and body.step_id not in step_ids:
        raise ApiError(422, "INVALID_TOUR_EVENT", "Unknown tour step.")
    if body.event == "step" and body.step_id is None:
        raise ApiError(422, "INVALID_TOUR_EVENT", "A step event requires a step.")
    if body.event in ("opened", "started", "completed") and body.step_id is not None:
        raise ApiError(422, "INVALID_TOUR_EVENT", "This tour event cannot reference a step.")
    await db.tour_events.insert_one({
        "userId": user.id,
        "tourId": tour.id,
        "tourVersion": tour.version,
        "event": body.event,
        "stepId": body.step_id,
        "at": utcnow(),
    })
    return await get_progress(user, tour)
