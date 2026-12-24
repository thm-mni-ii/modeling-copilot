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
    SchemaDraft,
    SchemaReview,
    TestDataRequest,
    TestDataModels,
    TestDataRun,
    UserTest,
    UserTestExplanation,
    UserTestPrediction,
    UserTestStart,
)
from modeling_api.services import database_generations as service
from modeling_api.services import design_checks, test_data, user_databases, user_tests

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


@router.get("/database-generations/{generation_id}/database/test-data/models", response_model=TestDataModels)
async def test_data_models(generation_id: str, user: CurrentUser) -> TestDataModels:
    await service.open_database(generation_id, user)
    return TestDataModels.model_validate(await test_data.models())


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


@router.post("/models/{model_id}/user-tests", status_code=201, response_model=UserTest)
async def start_user_test(model_id: UUID, body: UserTestStart, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.start(model_id, body, user))


@router.get("/models/{model_id}/user-tests/latest", response_model=UserTest | None)
async def latest_user_test(model_id: UUID, user: CurrentUser) -> UserTest | None:
    result = await user_tests.latest(model_id, user)
    return UserTest.model_validate(result) if result else None


@router.get("/user-tests/{test_id}", response_model=UserTest)
async def get_user_test(test_id: str, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.detail(test_id, user))


@router.post("/user-tests/{test_id}/prepare", response_model=UserTest)
async def prepare_user_test(test_id: str, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.prepare(test_id, user))


@router.post("/user-tests/{test_id}/prediction", response_model=UserTest)
async def predict_outcome(test_id: str, body: UserTestPrediction, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.predict(test_id, body, user))


@router.post("/user-tests/{test_id}/try", response_model=UserTest)
async def carry_out_case(test_id: str, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.carry_out(test_id, user))


@router.post("/user-tests/{test_id}/explanation", response_model=UserTest)
async def explain_outcome(test_id: str, body: UserTestExplanation, user: CurrentUser) -> UserTest:
    return UserTest.model_validate(await user_tests.explain(test_id, body.text, user))
