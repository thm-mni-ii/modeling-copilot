import { defineStore } from 'pinia'
import { ref } from 'vue'
import authService from '@/services/auth/auth.service'

export const useUserStore = defineStore('user', () => {
  const globalRole = ref<string | null>(null)
  const userId = ref<string | null>(null)
  const displayName = ref<string | null>(null)
  const loaded = ref(false)

  // Fetches the token claims from the backend only once, then serves them from state
  const ensureGlobalRole = async () => {
    if (!loaded.value) {
      try {
        const response = await authService.getMe()
        const claims = response.data
        globalRole.value = claims.globalRole ?? null
        userId.value = claims.id === undefined || claims.id === null ? null : String(claims.id)
        const name = (...keys: string[]) => keys.map((key) => claims[key]).find((value): value is string => typeof value === 'string' && !!value.trim())?.trim()
        const fullName = [name('given_name', 'prename'), name('family_name', 'surname')].filter(Boolean).join(' ')
        displayName.value = fullName || name('name') || null
      } catch {
        globalRole.value = null
        userId.value = null
        displayName.value = null
      }
      loaded.value = true
    }
    return globalRole.value
  }

  const reset = () => {
    globalRole.value = null
    userId.value = null
    displayName.value = null
    loaded.value = false
  }

  return { globalRole, userId, displayName, loaded, ensureGlobalRole, reset }
})
