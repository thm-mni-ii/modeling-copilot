import type { AxiosResponse } from 'axios'
import httpClient from '@/services/api/httpClient'
import type { ApiId } from '@/services/api/types/common'
import type { DatabaseGeneration, DatabaseColumnType, DatabaseLogEntry, DatabaseResult, DatabaseTable, DesignCheck, ReviewedTable, TableDraft, TestDataModels, TestDataRequest, TestDataRun, UserTest } from '@/services/api/types/databaseGeneration'

type Values = Record<string, string | null>
const tableUrl = (generationId: ApiId, table: string) => `/v1/database-generations/${generationId}/database/tables/${encodeURIComponent(table)}`

export default {
  start: (modelId: ApiId): Promise<AxiosResponse<DatabaseGeneration>> => httpClient.post(`/v1/models/${modelId}/database-generations`),
  latest: (modelId: ApiId): Promise<AxiosResponse<DatabaseGeneration | null>> => httpClient.get(`/v1/models/${modelId}/database-generations/latest`),
  get: (generationId: ApiId): Promise<AxiosResponse<DatabaseGeneration>> => httpClient.get(`/v1/database-generations/${generationId}`),
  review: (generationId: ApiId): Promise<AxiosResponse<{ tables: TableDraft[] }>> => httpClient.get(`/v1/database-generations/${generationId}/review`),
  confirm: (generationId: ApiId, tables: ReviewedTable[]): Promise<AxiosResponse<DatabaseGeneration>> => httpClient.post(`/v1/database-generations/${generationId}/review`, { tables }),
  /** Builds the database again from the stored SQL; rows in the current one are lost. */
  createDatabase: (generationId: ApiId): Promise<AxiosResponse<DatabaseGeneration>> => httpClient.post(`/v1/database-generations/${generationId}/database`),
  query: (generationId: ApiId, sql: string, source: 'sql' | 'log'): Promise<AxiosResponse<DatabaseResult>> => httpClient.post(`/v1/database-generations/${generationId}/database/query`, { sql, source }),
  log: (generationId: ApiId): Promise<AxiosResponse<DatabaseLogEntry[]>> => httpClient.get(`/v1/database-generations/${generationId}/database/log`),
  /** Runs for several minutes; the rows are added to those already there. */
  generateTestData: (generationId: ApiId, request: TestDataRequest): Promise<AxiosResponse<TestDataRun>> => httpClient.post(`/v1/database-generations/${generationId}/database/test-data`, request),
  testDataModels: (generationId: ApiId): Promise<AxiosResponse<TestDataModels>> => httpClient.get(`/v1/database-generations/${generationId}/database/test-data/models`),
  latestTestData: (generationId: ApiId): Promise<AxiosResponse<TestDataRun | null>> => httpClient.get(`/v1/database-generations/${generationId}/database/test-data/latest`),
  /** At most one check per stage. */
  designChecks: (generationId: ApiId): Promise<AxiosResponse<DesignCheck[]>> => httpClient.get(`/v1/database-generations/${generationId}/design-checks`),
  checkDesign: (generationId: ApiId, stage: DesignCheck['stage']): Promise<AxiosResponse<DesignCheck>> => httpClient.post(`/v1/database-generations/${generationId}/design-checks`, { stage }),
  /** `continues` tries the last case again first. */
  startUserTest: (modelId: ApiId, continues: boolean, task: string): Promise<AxiosResponse<UserTest>> => httpClient.post(`/v1/models/${modelId}/user-tests`, { continues, task }),
  latestUserTest: (modelId: ApiId): Promise<AxiosResponse<UserTest | null>> => httpClient.get(`/v1/models/${modelId}/user-tests/latest`),
  userTest: (testId: ApiId): Promise<AxiosResponse<UserTest>> => httpClient.get(`/v1/user-tests/${testId}`),
  /** Fills and checks the database; the test then reports its progress in `stage`. */
  prepareUserTest: (testId: ApiId): Promise<AxiosResponse<UserTest>> => httpClient.post(`/v1/user-tests/${testId}/prepare`),
  predict: (testId: ApiId, prediction: NonNullable<UserTest['prediction']>): Promise<AxiosResponse<UserTest>> => httpClient.post(`/v1/user-tests/${testId}/prediction`, prediction),
  carryOut: (testId: ApiId): Promise<AxiosResponse<UserTest>> => httpClient.post(`/v1/user-tests/${testId}/try`),
  explain: (testId: ApiId, text: string): Promise<AxiosResponse<UserTest>> => httpClient.post(`/v1/user-tests/${testId}/explanation`, { text }),
  tables: (generationId: ApiId): Promise<AxiosResponse<DatabaseTable[]>> => httpClient.get(`/v1/database-generations/${generationId}/database/tables`),
  rows: (generationId: ApiId, table: string): Promise<AxiosResponse<DatabaseResult>> => httpClient.get(tableUrl(generationId, table)),
  insertRow: (generationId: ApiId, table: string, values: Values): Promise<AxiosResponse<void>> => httpClient.post(tableUrl(generationId, table), { values }),
  updateRow: (generationId: ApiId, table: string, key: Values, values: Values): Promise<AxiosResponse<void>> => httpClient.patch(tableUrl(generationId, table), { key, values }),
  /** `primaryKey` lists all columns of the new key, null keeps the current one. */
  alterTable: (generationId: ApiId, table: string, columns: DatabaseColumnType[], primaryKey: string[] | null, allowLoss: boolean): Promise<AxiosResponse<void>> => httpClient.post(`${tableUrl(generationId, table)}/alter`, { columns, primaryKey, allowLoss }),
  deleteRow: (generationId: ApiId, table: string, key: Values): Promise<AxiosResponse<void>> => httpClient.post(`${tableUrl(generationId, table)}/delete`, { key })
}
