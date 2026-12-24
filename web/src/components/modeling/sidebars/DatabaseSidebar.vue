<template>
  <UserTestRun v-if="modelId && guided" :key="modelId" :model-id="modelId" :test-id="testId" @leave="leave" />
  <DatabaseGenerationSidebar v-else-if="!loading" :model-id="modelId" :open-test="Boolean(testId)" @guided="enter" />
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import databaseGenerations from '@/services/databaseGenerations'
import DatabaseGenerationSidebar from './DatabaseGenerationSidebar.vue'
import UserTestRun from './UserTestRun.vue'

const props = defineProps<{ modelId: string | null }>()

const guided = ref(false)
/** The test to go on with; null starts a new one. */
const testId = ref<string | null>(null)
const enter = (fresh: boolean) => {
  if (fresh) testId.value = null
  guided.value = true
}
const leave = (id: string | null) => {
  testId.value = id
  guided.value = false
}

// The panel unmounts with its tab. A person in the middle of a user test comes back to it.
const loading = ref(true)
watch(() => props.modelId, async (modelId, _previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  leave(null)
  loading.value = true
  try {
    if (!modelId) return
    const [test, generation] = await Promise.all([databaseGenerations.latestUserTest(modelId), databaseGenerations.latest(modelId)])
    if (!active || !test.data || test.data.generationId !== generation.data?.id) return
    testId.value = test.data.id
    guided.value = true
  } catch { /* The single steps load on their own and say what is wrong. */ } finally {
    if (active) loading.value = false
  }
}, { immediate: true })
</script>
