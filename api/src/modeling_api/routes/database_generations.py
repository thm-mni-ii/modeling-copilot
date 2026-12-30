"""Administrator endpoints for deriving a database from a model."""

from uuid import UUID

from fastapi import APIRouter

from modeling_api.routes.deps import CurrentUser
from modeling_api.schemas.database_generations import (
    DatabaseGeneration,
    DatabaseLogEntry,
    DatabaseResult,
    DatabaseRow,
    DatabaseStatement,
    DatabaseTable,
    DatabaseTableChange,
    DesignCheck,
    DesignCheckRequest,
    DesignEvidenceList,
    EvidenceOutcome,
    SchemaDraft,
    SchemaReview,
    TestDataRequest,
    TestDataRun,
)
from modeling_api.services import database_generations as service
from modeling_api.services import design_checks, design_evidence, test_data, user_databases

router = APIRouter(tags=["Database generation"])


@router.post("/models/{model_id}/database-generations", status_code=201, response_model=DatabaseGeneration)
async def start_generation(model_id: UUID, user: CurrentUser) -> DatabaseGeneration:
    return DatabaseGeneration.model_validate(await service.start(model_id, user))


@router.get("/models/{model_id}/database-generations/latest", response_model=DatabaseGeneration | None)
async def latest_generation(model_id: UUID, user: CurrentUser) -> DatabaseGeneration | None:
    result = await service.latest(model_id, user)
    return DatabaseGeneration.model_validate(result) if result else None


@router.get("/database-generations/{generation_id}", response_model=DatabaseGeneration)
async def get_generation(generation_id: str, user: CurrentUser) -> DatabaseGeneration:
    return DatabaseGeneration.model_validate(await service.detail(generation_id, user))


@router.get("/database-generations/{generation_id}/review", response_model=SchemaDraft)
async def get_review(generation_id: str, user: CurrentUser) -> SchemaDraft:
    return SchemaDraft.model_validate(await service.draft(generation_id, user))


@router.post("/database-generations/{generation_id}/review", response_model=DatabaseGeneration)
async def confirm_review(generation_id: str, body: SchemaReview, user: CurrentUser) -> DatabaseGeneration:
    return DatabaseGeneration.model_validate(await service.confirm(generation_id, body, user))


@router.post("/database-generations/{generation_id}/database", response_model=DatabaseGeneration)
async def create_database(generation_id: str, user: CurrentUser) -> DatabaseGeneration:
    """Build the database again from the stored SQL; it replaces the current one of the user."""
    return DatabaseGeneration.model_validate(await service.create_database(generation_id, user))


@router.post("/database-generations/{generation_id}/database/query", response_model=DatabaseResult)
async def run_statement(generation_id: str, body: DatabaseStatement, user: CurrentUser) -> DatabaseResult:
    await service.open_database(generation_id, user)
    return DatabaseResult.model_validate(await user_databases.execute(user.id, generation_id, body.source, body.sql))


@router.get("/database-generations/{generation_id}/database/log", response_model=list[DatabaseLogEntry])
async def list_log(generation_id: str, user: CurrentUser) -> list[DatabaseLogEntry]:
    await service.open_database(generation_id, user)
    return [DatabaseLogEntry.model_validate(entry) for entry in await user_databases.activity(user.id, generation_id)]


@router.get("/database-generations/{generation_id}/database/tables", response_model=list[DatabaseTable])
async def list_tables(generation_id: str, user: CurrentUser) -> list[DatabaseTable]:
    await service.open_database(generation_id, user)
    return [DatabaseTable.model_validate(table) for table in await user_databases.tables(user.id)]


@router.get("/database-generations/{generation_id}/database/tables/{table}", response_model=DatabaseResult)
async def list_rows(generation_id: str, table: str, user: CurrentUser) -> DatabaseResult:
    await service.open_database(generation_id, user)
    return DatabaseResult.model_validate(await user_databases.rows(user.id, table))


@router.post("/database-generations/{generation_id}/database/tables/{table}", status_code=204)
async def insert_row(generation_id: str, table: str, body: DatabaseRow, user: CurrentUser) -> None:
    await service.open_database(generation_id, user)
    await user_databases.insert_row(user.id, generation_id, table, body.values)


@router.patch("/database-generations/{generation_id}/database/tables/{table}", status_code=204)
async def update_row(generation_id: str, table: str, body: DatabaseRow, user: CurrentUser) -> None:
    await service.open_database(generation_id, user)
    await user_databases.update_row(user.id, generation_id, table, body.key, body.values)


@router.post("/database-generations/{generation_id}/database/tables/{table}/alter", status_code=204)
async def alter_table(generation_id: str, table: str, body: DatabaseTableChange, user: CurrentUser) -> None:
    await service.open_database(generation_id, user)
    await user_databases.alter_table(user.id, generation_id, table, [column.model_dump() for column in body.columns], body.primary_key, body.allow_loss)


@router.post("/database-generations/{generation_id}/database/tables/{table}/delete", status_code=204)
async def delete_row(generation_id: str, table: str, body: DatabaseRow, user: CurrentUser) -> None:
    """POST, because the key of the row does not belong into a logged address."""
    await service.open_database(generation_id, user)
    await user_databases.delete_row(user.id, generation_id, table, body.key)


@router.post("/database-generations/{generation_id}/database/test-data", status_code=201, response_model=TestDataRun)
async def generate_test_data(generation_id: str, body: TestDataRequest, user: CurrentUser) -> TestDataRun:
    """Rows are added to those already there."""
    return TestDataRun.model_validate(await test_data.start(generation_id, body, user))


@router.get("/database-generations/{generation_id}/database/test-data/latest", response_model=TestDataRun | None)
async def latest_test_data(generation_id: str, user: CurrentUser) -> TestDataRun | None:
    await service.open_database(generation_id, user)
    result = await test_data.latest(generation_id, user)
    return TestDataRun.model_validate(result) if result else None


@router.post("/database-generations/{generation_id}/design-checks", status_code=201, response_model=DesignCheck)
async def check_design(generation_id: str, body: DesignCheckRequest, user: CurrentUser) -> DesignCheck:
    return DesignCheck.model_validate(await design_checks.start(generation_id, body.stage, user))


@router.get("/database-generations/{generation_id}/design-checks", response_model=list[DesignCheck])
async def latest_design_checks(generation_id: str, user: CurrentUser) -> list[DesignCheck]:
    """At most one check per stage."""
    return [DesignCheck.model_validate(check) for check in await design_checks.latest(generation_id, user)]


@router.post("/database-generations/{generation_id}/design-evidence", status_code=201, response_model=DesignEvidenceList)
async def collect_design_evidence(generation_id: str, user: CurrentUser) -> DesignEvidenceList:
    return DesignEvidenceList.model_validate(await design_evidence.start(generation_id, user))


@router.get("/database-generations/{generation_id}/design-evidence/latest", response_model=DesignEvidenceList | None)
async def latest_design_evidence(generation_id: str, user: CurrentUser) -> DesignEvidenceList | None:
    result = await design_evidence.latest(generation_id, user)
    return DesignEvidenceList.model_validate(result) if result else None


@router.post("/design-evidence/{evidence_id}/items/{item_id}/run", response_model=EvidenceOutcome)
async def run_evidence_item(evidence_id: str, item_id: str, user: CurrentUser) -> EvidenceOutcome:
    return EvidenceOutcome.model_validate(await design_evidence.run(evidence_id, item_id, user))
