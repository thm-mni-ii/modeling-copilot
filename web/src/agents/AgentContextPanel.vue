<template>
  <div class="agent-context">
    <div v-if="!stats.last" class="agent-context__hint">Noch keine Modellaufrufe.</div>
    <template v-else>
      <div class="agent-context__headline">
        {{ fmt(stats.last.used) }} / {{ fmt(stats.last.contextWindow) }} Token ({{ percent }} %)
        <span class="agent-context__label">{{ stats.last.exact ? 'exakt' : 'geschätzt' }}</span>
      </div>
      <div class="agent-context__bar" role="img" :aria-label="`Kontextfenster: ${fmt(stats.last.used)} von ${fmt(stats.last.contextWindow)} Token belegt`">
        <div v-for="part in parts" :key="part.key" class="agent-context__part" :style="{ width: `${part.width}%`, background: part.color }" />
      </div>
      <div v-if="stats.last.exact" class="agent-context__hint">Aufteilung geschätzt, Summe exakt</div>
      <ul class="agent-context__legend">
        <li v-for="part in parts" :key="part.key">
          <span class="agent-context__swatch" :style="{ background: part.color }" />
          <span class="agent-context__name">{{ part.label }}</span>
          <span class="agent-context__value">{{ fmt(part.tokens) }}</span>
        </li>
      </ul>
      <dl class="agent-context__stats">
        <dt>Modellaufrufe</dt>
        <dd>{{ stats.totals.modelCalls }}</dd>
        <dt>Eingabe-Token</dt>
        <dd>{{ stats.totals.exactCalls ? fmt(stats.totals.inputTokens) : '–' }}</dd>
        <dt>Ausgabe-Token</dt>
        <dd>{{ stats.totals.exactCalls ? fmt(stats.totals.outputTokens) : '–' }}</dd>
        <template v-if="stats.lastRun">
          <dt>Letzter Lauf</dt>
          <dd>{{ stats.lastRun.calls }} Aufrufe, {{ stats.lastRun.exact ? `${fmt(stats.lastRun.inputTokens)} ein / ${fmt(stats.lastRun.outputTokens)} aus` : 'Token geschätzt' }}</dd>
        </template>
      </dl>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ContextStats } from './useAgentSession'

const props = defineProps<{ stats: ContextStats }>()

const fmt = (value: number) => value.toLocaleString('de-DE')

const percent = computed(() => {
  const last = props.stats.last
  return last && last.contextWindow > 0 ? Math.round((last.used / last.contextWindow) * 100) : 0
})

// An exact total is authoritative: the estimated segments are scaled to add up to it.
const parts = computed(() => {
  const last = props.stats.last
  if (!last) return []
  const { system, tools, history, tool_results } = last.segments
  const estimated = system + tools + history + tool_results
  const scale = last.exact && estimated > 0 ? last.used / estimated : 1
  const window = last.contextWindow || 1
  return [
    { key: 'system', label: 'System', tokens: system * scale, color: 'rgb(var(--v-theme-primary))' },
    { key: 'tools', label: 'Werkzeuge', tokens: tools * scale, color: 'rgb(var(--v-theme-secondary))' },
    { key: 'history', label: 'Verlauf', tokens: history * scale, color: 'rgb(var(--v-theme-info))' },
    { key: 'tool_results', label: 'Werkzeugergebnisse', tokens: tool_results * scale, color: 'rgb(var(--v-theme-warning))' },
    { key: 'free', label: 'Frei', tokens: last.free, color: 'rgb(var(--v-theme-surface-variant))' }
  ].map((part) => ({ ...part, tokens: Math.round(part.tokens), width: Math.min(100, (part.tokens / window) * 100) }))
})
</script>

<style scoped>
.agent-context {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  font-size: 12px;
  border-bottom: 1px solid rgba(var(--v-theme-outline), 0.1);
}

.agent-context__hint,
.agent-context__label {
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.agent-context__headline {
  font-size: 13px;
  font-weight: 500;
}

.agent-context__bar {
  display: flex;
  height: 8px;
  border-radius: 4px;
  overflow: hidden;
  background: rgb(var(--v-theme-surface-variant));
}

.agent-context__part {
  flex: none;
  height: 100%;
}

.agent-context__legend {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.agent-context__legend li {
  display: flex;
  align-items: center;
  gap: 6px;
}

.agent-context__swatch {
  flex: none;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}

.agent-context__name {
  flex: 1;
}

.agent-context__value {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.agent-context__stats {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px 12px;
  margin: 0;
}

.agent-context__stats dt {
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.agent-context__stats dd {
  margin: 0;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
</style>
