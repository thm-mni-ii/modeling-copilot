import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { useUserStore } from '@/stores/userStore'
import { useBearerToken } from '@/composables/useBearerToken'
import { mayManageAll } from '@/collab/rooms/access'
import learningPaths from '@/services/learningPaths'

interface NavigationItem {
  title: string
  description: string
  icon: string
  route: string
}

const workspaceItems: NavigationItem[] = [
  { title: 'My Models', description: 'Create models, continue your work, and manage saved versions.', icon: 'mdi-folder-outline', route: 'Models' },
  { title: 'Learning paths', description: 'Explore learning paths and continue your activities.', icon: 'mdi-map-marker-path', route: 'LearningPathRuns' },
  { title: 'Submissions', description: 'Submit Models and Get Feedback', icon: 'mdi-comment-check-outline', route: 'Submissions' },
  { title: 'Join with code', description: 'Enter the code of a shared model to join it.', icon: 'mdi-keyboard-outline', route: 'JoinCode' }
]

const administrationItems: NavigationItem[] = [
  { title: 'Diagram languages', description: 'Create, edit, and publish diagram languages.', icon: 'mdi-shape-outline', route: 'DiagramLanguages' },
  { title: 'Tasks', description: 'Create and manage modeling tasks and their releases.', icon: 'mdi-clipboard-text-outline', route: 'Tasks' },
  { title: 'Evaluation Lab', description: 'Manage synonyms, run submission test cases and analyze workflow results live.', icon: 'mdi-flask-outline', route: 'EvaluationLab' },
  { title: 'Test Database Generation', description: 'Draw a UML, ERM or SERM model and follow each step from diagram to SQL.', icon: 'mdi-database-cog-outline', route: 'DatabaseGeneration' },
  { title: 'Path templates', description: 'Build and publish learning paths with tasks and surveys.', icon: 'mdi-map-plus', route: 'LearningPathTemplates' },
  { title: 'Surveys', description: 'Create, edit, and publish questionnaires.', icon: 'mdi-form-select', route: 'Surveys' },
  { title: 'Collaboration', description: 'Manage collaboration rooms, groups, and shared models.', icon: 'mdi-account-group-outline', route: 'Collab' }
]

const analyticsItem: NavigationItem = { title: 'Analytics', description: 'Review usage, tours, learning path progress and survey results.', icon: 'mdi-chart-box-outline', route: 'Analytics' }

// Both the home tiles and the navigation menu use the same visibility rules.
export const useNavigationStore = defineStore('navigation', () => {
  const userStore = useUserStore()
  const { bearerToken } = useBearerToken()
  const isAdmin = computed(() => userStore.globalRole === 'ADMIN')
  const canManageCollaboration = ref(false)
  const canViewPathProgress = ref(false)

  watch(bearerToken, async (token, _previous, onCleanup) => {
    let cancelled = false
    onCleanup(() => { cancelled = true })
    canViewPathProgress.value = false
    if (!token) return
    try {
      const access = (await learningPaths.progressAccess()).data
      if (!cancelled) canViewPathProgress.value = access.canView
    } catch {
      // Navigation remains restricted when permissions cannot be verified.
    }
  }, { immediate: true })

  watch(
    [bearerToken, isAdmin],
    async ([token, admin], _previous, onCleanup) => {
      let cancelled = false
      onCleanup(() => {
        cancelled = true
      })
      canManageCollaboration.value = false
      if (!token || !admin) return
      const allowed = await mayManageAll()
      if (!cancelled) canManageCollaboration.value = allowed
    },
    { immediate: true }
  )

  const adminItems = computed(() => [
    ...(isAdmin.value ? administrationItems.filter((item) => item.route !== 'Collab' || canManageCollaboration.value) : []),
    ...(canViewPathProgress.value ? [analyticsItem] : [])
  ])

  return { workspaceItems, adminItems, isAdmin, canViewPathProgress }
})
