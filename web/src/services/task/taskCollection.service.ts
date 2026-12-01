import type { AxiosResponse } from 'axios'
import httpClient from '@/services/api/httpClient'
import type { ApiId } from '@/services/api/types/common'
import type { TaskCollection, TaskCollectionOverview } from '@/services/api/types/task'

class TaskCollectionService {
  overview(): Promise<AxiosResponse<TaskCollectionOverview>> {
    return httpClient.get('/v1/task-collections')
  }

  ownerNames(ownerIds: string[]): Promise<AxiosResponse<Record<string, string>>> {
    return httpClient.post('/v1/task-owners/names', { ownerIds })
  }

  create(name: string, taskIds: ApiId[] = []): Promise<AxiosResponse<TaskCollection>> {
    return httpClient.post('/v1/task-collections', { name, taskIds })
  }

  reorder(collectionId: ApiId, taskIds: ApiId[]): Promise<AxiosResponse<void>> {
    return httpClient.put(`/v1/task-collections/${collectionId}/order`, { taskIds })
  }

  rename(collectionId: ApiId, name: string): Promise<AxiosResponse<void>> {
    return httpClient.patch(`/v1/task-collections/${collectionId}`, { name })
  }

  remove(collectionId: ApiId): Promise<AxiosResponse<void>> {
    return httpClient.delete(`/v1/task-collections/${collectionId}`)
  }

  setTask(collectionId: ApiId, taskId: ApiId, included: boolean): Promise<AxiosResponse<void>> {
    return httpClient.request({ method: included ? 'put' : 'delete', url: `/v1/task-collections/${collectionId}/tasks/${taskId}` })
  }

  setFavorite(kind: 'tasks' | 'collections', id: ApiId, favorite: boolean): Promise<AxiosResponse<void>> {
    return httpClient.request({ method: favorite ? 'put' : 'delete', url: `/v1/task-favorites/${kind}/${id}` })
  }
}

export default new TaskCollectionService()
