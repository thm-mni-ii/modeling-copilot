import httpClient from '@/services/api/httpClient'

/** A room as the backend created or completed it. */
export interface AppliedRoom {
  name: string
  roomId: string
  created: boolean
  addedMembers: string[]
  workpieceIds: string[]
  missing: string[]
}

/** One group of a request: its members by login name or email and the tasks to give it. */
export interface GroupRequest {
  name: string
  usernames: string[]
  tasks: { taskId: string | null; versionId: string | null }[]
}

/** Wie das Backend Kurs- und Gruppennamen vergleicht: Groß-/Kleinschreibung und Leerzeichen zählen nicht (services/collab_kit/group_work.py). */
export const sameName = (text: string) => text.split(/\s+/).filter(Boolean).join(' ').toLowerCase()

/** Dieselbe Anfrage wie der Import: legt die Gruppen des Kurses an oder ergänzt sie um das, was ihnen fehlt. */
export const sendGroups = async (course: string, groups: GroupRequest[]) => (await httpClient.post<{ rooms: AppliedRoom[] }>('/v1/group-work', { course, groups })).data.rooms
