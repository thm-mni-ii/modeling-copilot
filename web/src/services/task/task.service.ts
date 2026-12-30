import type { AxiosResponse } from 'axios'
import httpClient from '@/services/api/httpClient'
import type { ApiId, ApiPage } from '@/services/api/types/common'
import type { ModelVersion } from '@/services/api/types/model'
import type { GuideCheck } from '@/services/learningPaths'
import type { CreateTask, CreateTaskVersion, PublishPreview, StartDraftGuideCheck, Task, TaskUsage, TaskVersion, TaskVersionInfo, TaskVisibility, UpdateTask } from '@/services/api/types/task'

class TaskService {
  list(skip = 0, limit = 20, options: { q?: string; archived?: boolean; mine?: boolean; visibility?: TaskVisibility } = {}): Promise<AxiosResponse<ApiPage<Task>>> {
    return httpClient.get('/v1/tasks', { params: { skip, limit, ...options } })
  }

  async listAll(options: { archived?: boolean; visibility?: TaskVisibility } = {}): Promise<Task[]> {
    const items: Task[] = []
    let total = 0
    do {
      const page = (await this.list(items.length, 100, options)).data
      items.push(...page.items)
      total = page.items.length ? page.total : 0
    } while (items.length < total)
    return items
  }

  get(taskId: ApiId): Promise<AxiosResponse<Task>> {
    return httpClient.get(`/v1/tasks/${taskId}`)
  }

  create(task: CreateTask): Promise<AxiosResponse<Task>> {
    return httpClient.post('/v1/tasks', task)
  }

  update(taskId: ApiId, task: UpdateTask): Promise<AxiosResponse<Task>> {
    return httpClient.patch(`/v1/tasks/${taskId}`, task)
  }

  listVersions(taskId: ApiId, skip = 0, limit = 20): Promise<AxiosResponse<ApiPage<TaskVersionInfo>>> {
    return httpClient.get(`/v1/tasks/${taskId}/versions`, { params: { skip, limit } })
  }

  /** The text and start model of `variant`; null is the complete task. Without it, learners get what the release gives by default. */
  getVersion(taskId: ApiId, versionId: ApiId, variant?: string | null): Promise<AxiosResponse<TaskVersion>> {
    return httpClient.get(`/v1/tasks/${taskId}/versions/${versionId}`, { params: variant === undefined ? {} : { variant: variant ?? '' } })
  }

  createVersion(taskId: ApiId, version: CreateTaskVersion): Promise<AxiosResponse<TaskVersion>> {
    return httpClient.post(`/v1/tasks/${taskId}/versions`, version)
  }

  previewPublishing(taskId: ApiId, version: CreateTaskVersion): Promise<AxiosResponse<PublishPreview>> {
    return httpClient.post(`/v1/tasks/${taskId}/publish-preview`, version)
  }

  usage(taskId: ApiId): Promise<AxiosResponse<TaskUsage[]>> {
    return httpClient.get(`/v1/tasks/${taskId}/usage`)
  }

  startGuideCheck(taskId: ApiId, check: StartDraftGuideCheck): Promise<AxiosResponse<GuideCheck>> {
    return httpClient.post(`/v1/tasks/${taskId}/guide-checks`, check)
  }

  guideCheck(taskId: ApiId, checkId: string): Promise<AxiosResponse<GuideCheck>> {
    return httpClient.get(`/v1/tasks/${taskId}/guide-checks/${checkId}`)
  }

  getSampleSolution(taskId: ApiId, versionId: ApiId, modelId: ApiId, modelVersionId: ApiId): Promise<AxiosResponse<ModelVersion>> {
    return httpClient.get(`/v1/tasks/${taskId}/versions/${versionId}/sample-solutions/${modelId}/${modelVersionId}`)
  }
}

export default new TaskService()
