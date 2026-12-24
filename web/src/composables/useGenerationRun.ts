import { computed, ref, watch } from 'vue'
import type { DatabaseGeneration, RelationalSchema, RelationalTable } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'
import { useEvaluationResult } from '@/composables/useEvaluationResult'
import { useModelWorkspaceStore } from '@/stores/modelWorkspace'
import { isFinished } from '@/utils/workflowSteps'

/** One run from the model to its database, with the two windows in which the person takes part. */
export function useGenerationRun() {
  const workspace = useModelWorkspaceStore()
  const generationId = ref('')
  const { result: generation, loading, error, reload } = useEvaluationResult<DatabaseGeneration>(
    () => generationId.value, id => databaseGenerations.get(id), () => Boolean(generationId.value))
  const stepOf = (id: string) => generation.value?.steps.find(step => step.id === id)
  const running = computed(() => Boolean(generationId.value && !error.value && generation.value?.state !== 'waiting' && !isFinished(generation.value?.state ?? 'queued')))
  const outdated = computed(() => workspace.dirty || generation.value?.submission.versionId !== workspace.baseVersionId)

  const reviewing = ref(false)
  const reviewable = computed(() => {
    // A confirmed schema is final unless no SQL could be created from it.
    if (generation.value?.state !== 'waiting' && stepOf('render_sql')?.status !== 'failed') return null
    return (stepOf('map_schema')?.result ?? null) as unknown as RelationalSchema | null
  })
  // Only a run started here opens the dialog by itself, and only once.
  let openFor = ''
  watch(() => generation.value?.state, state => {
    if (state === 'waiting' && generation.value?.id === openFor) {
      openFor = ''
      reviewing.value = true
    }
  })
  const follow = (id: string) => {
    reviewing.value = false
    openFor = id
    generationId.value = id
  }

  const browsing = ref(false)
  const database = computed(() => {
    const built = stepOf('database')?.result
    return built ? { expiresAt: String(built.expiresAt) } : null
  })
  // The confirmed schema still names the diagram element behind every table and column.
  const schema = computed(() => (stepOf('render_sql')?.result?.tables ?? []) as unknown as RelationalTable[])
  // The database opens by itself for the person who has just confirmed the schema.
  let browseFor = ''
  const browseWhenReady = () => {
    browseFor = generationId.value
    void reload()
  }
  watch(() => Boolean(database.value), ready => {
    if (!ready) browsing.value = false
    else if (browseFor && browseFor === generation.value?.id) browsing.value = true
    if (ready) browseFor = ''
  })

  return { generationId, generation, loading, error, reload, stepOf, running, outdated, reviewing, reviewable, follow, browsing, database, schema, browseWhenReady }
}
