<template>
  <section aria-label="Log" class="log">
    <div class="d-flex align-center">
      <h3 class="text-subtitle-2">Log</h3>
      <v-spacer />
      <v-btn v-if="entries.length > 2" size="x-small" variant="text" :append-icon="expanded ? 'mdi-chevron-down' : 'mdi-chevron-up'" :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? 'Show less' : 'Show more' }}</v-btn>
    </div>
    <p v-if="!entries.length" class="text-caption text-medium-emphasis">Every action and statement appears here.</p>
    <ol v-else ref="list" class="log-list" :class="{ expanded }">
      <li v-for="entry in newestFirst" :key="entry.id" class="log-entry">
        <time :datetime="entry.at" :title="new Date(entry.at).toLocaleString()" class="text-medium-emphasis">{{ timeText(entry.at) }}</time>
        <v-chip :color="SOURCES[entry.source].color" size="x-small" variant="tonal" label class="log-source">{{ SOURCES[entry.source].label }}</v-chip>
        <button type="button" class="log-statement" title="Copy to the SQL field" @click="emit('use', entry.sql)">
          <span class="log-sql">{{ entry.sql }}</span>
          <span v-if="entry.error" class="text-error">{{ entry.error }}</span>
          <span v-else class="text-medium-emphasis">{{ entry.rowCount === null ? 'done' : `${entry.rowCount} rows` }}</span>
        </button>
        <v-icon :icon="entry.error ? 'mdi-close-circle' : 'mdi-check-circle'" :color="entry.error ? 'error' : 'success'" size="16" :aria-label="entry.error ? 'Failed' : 'Successful'" role="img" />
        <!-- Building the database takes several statements; Reset does that. -->
        <v-btn v-if="SOURCES[entry.source].repeatable" icon="mdi-replay" size="x-small" variant="text" aria-label="Run again" title="Run again" :disabled="busy" @click="emit('repeat', entry.sql)" />
        <span v-else />
      </li>
    </ol>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { DatabaseLogEntry } from '@/services/api/types/databaseGeneration'

const props = defineProps<{ entries: DatabaseLogEntry[]; busy: boolean }>()
const emit = defineEmits<{ use: [sql: string]; repeat: [sql: string] }>()

const SOURCES: Record<DatabaseLogEntry['source'], { label: string; color: string; repeatable: boolean }> = {
  ui: { label: 'Table view', color: 'info', repeatable: true },
  sql: { label: 'Own SQL', color: 'primary', repeatable: true },
  log: { label: 'Run again', color: 'primary', repeatable: true },
  model: { label: 'From model', color: 'secondary', repeatable: false },
  generated: { label: 'Test data', color: 'success', repeatable: true },
  reset: { label: 'Reset', color: 'warning', repeatable: false }
}
const timeText = (at: string) => {
  const date = new Date(at)
  return date.toDateString() === new Date().toDateString() ? date.toLocaleTimeString() : date.toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })
}

const newestFirst = computed(() => [...props.entries].reverse())
const expanded = ref(false)
const list = ref<HTMLElement | null>(null)
watch(() => props.entries[props.entries.length - 1]?.id, async () => {
  await nextTick()
  if (list.value) list.value.scrollTop = 0
}, { immediate: true })
</script>

<style scoped>
.log { flex: 0 0 auto; }
/* About two entries; the rest is reached by scrolling or expanding. */
.log-list { max-height: 88px; margin: 0; padding: 0; overflow: auto; list-style: none; font-size: 0.75rem; }
.log-entry { display: grid; grid-template-columns: auto auto minmax(0, 1fr) auto 28px; align-items: start; gap: 8px; padding: 4px 0; border-top: 1px solid rgba(var(--v-theme-on-surface), 0.08); }
.log-source { justify-content: center; min-width: 74px; }
.log-statement { display: flex; flex-direction: column; text-align: left; overflow-wrap: anywhere; }
.log-sql { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 1; overflow: hidden; font-family: monospace; }
.log-list.expanded { max-height: 35vh; }
.expanded .log-sql { -webkit-line-clamp: 6; }
</style>
