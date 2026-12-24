<template>
  <ViewModeling v-if="modelId" :key="modelId" :model-id="modelId" database-generation />
  <v-container v-else>
    <v-alert v-if="error" type="error" variant="tonal">{{ error }}<template #append><v-btn variant="text" @click="open">Try again</v-btn></template></v-alert>
    <v-progress-linear v-else indeterminate aria-label="Preparing the test model" />
  </v-container>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ViewModeling from './ViewModeling.vue'
import languageService from '@/services/language/language.service'
import modelService from '@/services/model/model.service'
import { useModelWorkspaceStore, type WorkspaceLanguage } from '@/stores/modelWorkspace'

// Fixed IDs of the initial data: UML Class Diagram, ERM, SERM. Only these have mapping rules (relational-schema/src/roles.json).
const LANGUAGE_IDS = ['a7fb2523-f7a0-4d23-b476-72882454b9e8', 'b20cd790-923c-4c79-b308-e154cdad331b', 'a09ff8fb-5a26-4621-91e7-003cee10c555']

const workspace = useModelWorkspaceStore()
const modelId = ref<string | null>(null)
const error = ref('')

const findTestModel = async () => {
  let skip = 0, total = 0
  do {
    const { data } = await modelService.list(skip, 100, { taskBound: false, linked: false })
    const found = data.items.find(model => model.preferences.databaseGeneration === true && model.latestVersionId)
    if (found) return found.id
    skip += data.items.length
    total = data.items.length ? data.total : 0
  } while (skip < total)
  return null
}
const createTestModel = async () => {
  const languages = await Promise.all(LANGUAGE_IDS.map(async (id): Promise<WorkspaceLanguage> => {
    const language = (await languageService.get(id)).data
    if (!language.latestVersionId) throw new Error('A database language has no version.')
    return { languageId: id, versionId: language.latestVersionId, source: 'additional' }
  }))
  await workspace.startNew('Test Database Generation', languages)
  await workspace.updatePreferences({ ...workspace.preferences, databaseGeneration: true })
  await workspace.save()
  return workspace.model!.id
}
const open = async () => {
  error.value = ''
  try {
    modelId.value = await findTestModel() ?? await createTestModel()
  } catch {
    error.value = 'The test model could not be opened.'
  }
}
onMounted(open)
</script>
