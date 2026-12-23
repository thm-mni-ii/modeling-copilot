<template>
  <div class="syntax-sidebar">
    <p v-if="mode === 'free' && groups.length" class="syntax-sidebar__note">Hints about the notation. You can keep modeling and come back to them at any time.</p>
    <ul v-if="groups.length" class="syntax-sidebar__list">
      <li v-for="(group, index) in groups" :key="group.cell?.getId() ?? `general-${index}`">
        <component :is="group.cell ? 'button' : 'div'" :type="group.cell ? 'button' : undefined" class="syntax-issue" :style="{ borderLeftColor: `rgb(var(--v-theme-${color}))` }" :title="group.cell ? 'Show in the model' : undefined" @click="group.cell && emit('focus-cell', group.cell)">
          <span class="syntax-issue__title">
            <span>{{ group.label }}</span>
            <v-icon v-if="group.cell" size="14">mdi-crosshairs-gps</v-icon>
          </span>
          <span v-for="(message, position) in group.messages" :key="position" class="syntax-issue__message">{{ message }}</span>
        </component>
      </li>
    </ul>
    <div v-else class="syntax-sidebar__empty">No syntax issues found.</div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { Cell } from '@maxgraph/core'
import type { AutonomyMode } from '@/model/Autonomy'
import type { DiagramWarning } from '@/utils/multiplicity'
import { cellLabel } from '@/utils/syntaxMessages'

const props = defineProps<{
  warnings: DiagramWarning[]
  mode: AutonomyMode
  /** Theme color of the feedback mode. */
  color: string
}>()

const emit = defineEmits<{ 'focus-cell': [cell: Cell] }>()

const labelOf = (cell: Cell | null) => {
  if (!cell) return 'Model'
  return cell.isEdge() ? `${cellLabel(cell.getTerminal(true))} → ${cellLabel(cell.getTerminal(false))}` : cellLabel(cell)
}

// One entry per element, so its messages can be worked through together.
const groups = computed(() => {
  const byCell = new Map<Cell | null, string[]>()
  for (const { cell, message } of props.warnings) byCell.set(cell, [...(byCell.get(cell) ?? []), message])
  return [...byCell].map(([cell, messages]) => ({ cell, label: labelOf(cell), messages }))
})
</script>

<style scoped>
.syntax-sidebar {
  height: 100%;
  overflow-y: auto;
  padding: 8px;
}

.syntax-sidebar__note,
.syntax-sidebar__empty {
  padding: 4px 4px 10px;
  color: rgba(var(--v-theme-on-surface), 0.62);
  font-size: 12px;
  line-height: 1.5;
}

.syntax-sidebar__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  list-style: none;
}

.syntax-issue {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
  padding: 7px 9px;
  border-left: 3px solid;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.04);
  color: rgba(var(--v-theme-on-surface), 0.87);
  font-size: 12px;
  line-height: 1.4;
  text-align: left;
}

button.syntax-issue:hover,
button.syntax-issue:focus-visible {
  background: rgba(var(--v-theme-on-surface), 0.09);
}

.syntax-issue__title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-weight: 600;
}

.syntax-issue__title,
.syntax-issue__message {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
