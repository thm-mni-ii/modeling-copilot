<template>
  <!-- Paragraph by paragraph, in reading order: what is gone, then what replaces it. -->
  <div class="text-change text-body-2" role="group" :aria-label="label">
    <div v-for="(row, index) in rows" :key="index" class="text-change__row" :class="`text-change__row--${row.kind}`">
      <span v-if="row.kind !== 'same'" class="text-caption font-weight-medium text-change__kind">{{ row.kind === 'added' ? 'New' : 'Removed' }}</span>
      <!-- eslint-disable-next-line vue/no-v-html -- only keeps what the task editor's schema allows -->
      <div v-html="row.value" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { generateHTML, generateJSON } from '@tiptap/core'
import { diffRows } from '@/utils/textDiff'
import { createTaskEditorExtensions } from './taskEditorExtensions'

const props = withDefaults(defineProps<{ before: string; after: string; label?: string }>(), { label: 'Changes of the task text' })

const extensions = createTaskEditorExtensions()
const blocks = (html: string) => ((generateJSON(html, extensions).content ?? []) as Record<string, unknown>[]).map((block) => generateHTML({ type: 'doc', content: [block] }, extensions))
const rows = computed(() => diffRows(blocks(props.before), blocks(props.after)))
</script>

<style scoped>
.text-change {
  max-height: 45vh;
  overflow-y: auto;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16);
  border-radius: 6px;
  padding: 8px;
}
.text-change__row {
  padding: 4px 8px;
  border-left: 3px solid transparent;
}
.text-change__row--same {
  opacity: 0.75;
}
.text-change__row--added {
  border-left-color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.1);
}
.text-change__row--removed {
  border-left-color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.08);
}
.text-change__row--removed > div {
  text-decoration: line-through;
}
.text-change__row :deep(ul),
.text-change__row :deep(ol) {
  padding-left: 24px;
}
</style>
