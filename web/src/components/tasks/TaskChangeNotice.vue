<template>
  <v-alert v-if="notice" type="info" variant="tonal" density="compact" class="mb-3 flex-grow-0 flex-shrink-0" role="status" closable close-label="Close" @click:close="emit('close-notice')">
    <template v-if="notice.text">The text of this task has been updated. </template>
    <template v-if="notice.evaluation">The automatic evaluation of this task has been updated, so new feedback may differ from earlier feedback. </template>
    Your drawing and your progress are unchanged.
    <v-btn v-if="notice.text" size="small" variant="text" @click="shown = notice">See what changed</v-btn>
  </v-alert>
  <v-alert v-if="offer && !postponed" type="info" variant="tonal" density="compact" class="mb-3 flex-grow-0 flex-shrink-0" role="status">
    There is a newer text for this task. You decide whether to use it.
    <v-btn size="small" variant="tonal" @click="shown = offer">See what changed</v-btn>
    <v-btn size="small" variant="text" @click="postponed = true">Later</v-btn>
  </v-alert>

  <v-dialog :model-value="Boolean(shown)" max-width="760" :persistent="busy" @update:model-value="!$event && (shown = null)">
    <v-card v-if="shown" :title="offering ? 'Use the new task text?' : 'What changed in the task text'">
      <v-card-text>
        <TaskTextChange :before="shown.before ?? ''" :after="shown.after ?? ''" />
        <p class="text-body-2 mt-3 mb-0">Your drawing and your progress stay as they are. Marks and comments stay in paragraphs that did not change; the others remain in the history of your model.</p>
        <p v-if="offering && disabledReason" class="text-body-2 mt-2 mb-0">{{ disabledReason }}</p>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <template v-if="offering">
          <v-btn :disabled="busy" @click="later">Later</v-btn>
          <v-btn color="primary" variant="flat" :loading="busy" :disabled="Boolean(disabledReason)" @click="emit('accept')">Use new text</v-btn>
        </template>
        <v-btn v-else @click="shown = null">Close</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ModelTaskUpdate } from '@/services/api/types/model'
import TaskTextChange from './TaskTextChange.vue'

const props = defineProps<{ notice: ModelTaskUpdate | null; offer: ModelTaskUpdate | null; busy: boolean; disabledReason?: string }>()
const emit = defineEmits<{ accept: []; 'close-notice': [] }>()

const shown = ref<ModelTaskUpdate | null>(null)
// Until the model is opened again.
const postponed = ref(false)
const offering = computed(() => Boolean(shown.value) && shown.value === props.offer)
const later = () => {
  postponed.value = true
  shown.value = null
}
watch(() => props.offer, () => {
  postponed.value = false
  shown.value = null
})
</script>
