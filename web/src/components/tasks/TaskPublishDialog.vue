<template>
  <v-dialog :model-value="modelValue" max-width="760" :persistent="busy" @update:model-value="$emit('update:modelValue', $event)">
    <v-card title="Publish task">
      <v-progress-linear v-if="loading" indeterminate color="primary" />
      <v-card-text class="publish">
        <v-alert v-if="error" type="error" variant="tonal" density="compact" role="alert">{{ error }}<v-btn size="small" variant="text" @click="load">Retry</v-btn></v-alert>
        <template v-if="preview">
          <v-alert v-for="problem in preview.problems" :key="problem" type="error" variant="tonal" density="compact" role="alert">{{ problem }}</v-alert>
          <v-alert v-for="hint in preview.hints" :key="hint" type="warning" variant="tonal" density="compact">{{ hint }}</v-alert>
          <p class="text-body-2 mb-0">
            Everyone who starts this task from now on gets this state<template v-if="preview.stations.length">, also in: {{ preview.stations.join('; ') }}</template>.
            <template v-if="preview.started">{{ count(preview.started, ['is', 'are']) }} already begun and not completed. Drawings and progress are never changed.</template>
          </p>

          <section v-if="preview.text.changed && preview.started" aria-labelledby="publish-text">
            <h3 id="publish-text" class="text-subtitle-2">Task text</h3>
            <v-radio-group v-if="preview.text.affected" v-model="text" density="compact" hide-details aria-labelledby="publish-text" :disabled="busy">
              <v-radio value="offer" :label="`Offer it to begun work (${preview.text.affected}): learners see what changed and decide`" />
              <v-radio value="enforce" :label="`Change it in begun work (${preview.text.affected}): learners are told when they next open it`" />
              <v-radio value="new" label="Only for new starters" />
            </v-radio-group>
            <p v-else-if="!preview.text.blocked.length" class="text-body-2 mb-0">No begun work shows a text that changed.</p>
            <p v-for="entry in preview.text.blocked" :key="entry.reason" class="text-body-2 mb-0">{{ count(entry.models, ['keeps', 'keep']) }} the previous text: {{ entry.reason }}</p>
          </section>

          <section v-if="preview.evaluation.changed && preview.started" aria-labelledby="publish-evaluation">
            <h3 id="publish-evaluation" class="text-subtitle-2">Sample solution and evaluation</h3>
            <v-radio-group v-if="preview.evaluation.affected" v-model="evaluation" density="compact" hide-details aria-labelledby="publish-evaluation" :disabled="busy">
              <v-radio value="all" :label="`Also evaluate begun work with it (${preview.evaluation.affected})`" />
              <v-radio value="new" label="Only for new starters" />
            </v-radio-group>
            <p v-for="entry in preview.evaluation.blocked" :key="entry.reason" class="text-body-2 mb-0">{{ count(entry.models, ['keeps', 'keep']) }} the previous evaluation: {{ entry.reason }}</p>
          </section>

          <section v-if="preview.newStartersOnly.length && preview.started" aria-labelledby="publish-new">
            <h3 id="publish-new" class="text-subtitle-2">Only for new starters</h3>
            <ul class="text-body-2 pl-5">
              <li v-for="change in preview.newStartersOnly" :key="change">{{ change }}</li>
            </ul>
          </section>

          <v-expansion-panels v-if="preview.texts.length" variant="accordion">
            <v-expansion-panel v-for="change in preview.texts" :key="change.name ?? ''" :title="change.name ? `Text changes of variant “${change.name}”` : 'Text changes'">
              <v-expansion-panel-text><TaskTextChange :before="change.before" :after="change.after" /></v-expansion-panel-text>
            </v-expansion-panel>
          </v-expansion-panels>
        </template>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn :disabled="busy" @click="$emit('update:modelValue', false)">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :loading="busy" :disabled="!preview || preview.problems.length > 0" @click="confirm">Publish</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import taskService from '@/services/task/task.service'
import type { CreateTaskVersion, PublishPreview, TaskRollout } from '@/services/api/types/task'
import TaskTextChange from './TaskTextChange.vue'

const props = defineProps<{ modelValue: boolean; taskId: string; version: CreateTaskVersion; busy: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; confirm: [rollout: TaskRollout] }>()

const preview = ref<PublishPreview | null>(null)
const loading = ref(false)
const error = ref('')
const text = ref<TaskRollout['text']>('offer')
const evaluation = ref<TaskRollout['evaluation']>('all')
const count = (models: number, verb: [one: string, many: string]) => (models === 1 ? `1 model ${verb[0]}` : `${models} models ${verb[1]}`)

let request = 0
const load = async () => {
  const current = ++request
  preview.value = null
  error.value = ''
  loading.value = true
  try {
    const { data } = await taskService.previewPublishing(props.taskId, props.version)
    if (current === request) preview.value = data
  } catch (caught) {
    if (current === request) error.value = (caught as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The consequences of publishing could not be determined.'
  } finally {
    if (current === request) loading.value = false
  }
}
watch(() => props.modelValue, (open) => {
  if (!open) {
    request++
    return
  }
  text.value = 'offer'
  evaluation.value = 'all'
  void load()
}, { immediate: true })

const confirm = () => {
  if (!preview.value || props.busy) return
  emit('confirm', { text: preview.value.text.affected ? text.value : 'new', evaluation: preview.value.evaluation.affected ? evaluation.value : 'new' })
}
</script>

<style scoped>
.publish {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
