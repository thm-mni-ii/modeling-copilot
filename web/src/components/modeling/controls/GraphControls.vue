<template>
  <div class="graph-controls">
    <v-btn-group size="small" density="compact" variant="outlined">
      <v-btn :icon="snapToGrid ? 'mdi-grid' : 'mdi-grid-off'" :color="snapToGrid ? 'primary' : 'grey'" title="Toggle grid" @click="emit('toggle-grid')" />
      <v-btn icon="mdi-refresh" title="Reload grid" @click="emit('force-grid-repaint')" />
      <v-tooltip location="top" transition="scale-transition">
        <template #activator="{ props: activatorProps }">
          <v-btn v-bind="activatorProps" icon="mdi-information-outline" aria-label="Show keyboard shortcuts" />
        </template>
        <div class="shortcut-tooltip-content">
          <div><strong>Keyboard shortcuts</strong></div>
          <div>Ctrl+A: Select all</div>
          <div>Ctrl+C: Copy</div>
          <div>Ctrl+V: Paste</div>
          <div>Ctrl+D: Duplicate</div>
          <div>Ctrl+Z: Undo</div>
          <div>Ctrl+Y: Redo</div>
          <div>Del: Delete</div>
          <div>Esc: Clear selection</div>
          <div>Arrow keys: Move selection, or the canvas if nothing is selected</div>
          <div>+ / −: Zoom in/out</div>
          <div>Mouse wheel on canvas: Zoom in/out</div>
        </div>
      </v-tooltip>
    </v-btn-group>
    <v-btn-group size="small" density="compact" variant="outlined">
      <v-btn icon="mdi-magnify-minus" title="Zoom out (−)" @click="emit('zoom-out')" />
      <v-menu location="top">
        <template #activator="{ props: activatorProps }">
          <v-btn v-bind="activatorProps" class="zoom-level" append-icon="mdi-menu-up" title="Zoom level" :aria-label="`Zoom level: ${percent} %`">{{ percent }} %</v-btn>
        </template>
        <v-list density="compact">
          <v-list-item prepend-icon="mdi-fit-to-page" title="Fit to window" @click="emit('fit-to-window')" />
          <v-divider />
          <v-list-item v-for="level in ZOOM_LEVELS" :key="level" :title="`${level} %`" :active="level === percent" @click="emit('zoom-to', level / 100)" />
        </v-list>
      </v-menu>
      <v-btn icon="mdi-magnify-plus" title="Zoom in (+)" @click="emit('zoom-in')" />
    </v-btn-group>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useGraphContext } from '@/composables/useGraphContext'

const ZOOM_LEVELS = [25, 50, 75, 100, 125, 150, 200]

const props = defineProps<{ scale: number }>()
const emit = defineEmits<{ 'zoom-in': []; 'zoom-out': []; 'zoom-to': [scale: number]; 'fit-to-window': []; 'toggle-grid': []; 'force-grid-repaint': [] }>()

const { snapToGrid } = useGraphContext()
const percent = computed(() => Math.round(props.scale * 100))
</script>

<style scoped>
.graph-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.zoom-level {
  min-width: 92px;
  text-transform: none;
  font-variant-numeric: tabular-nums;
}

.shortcut-tooltip-content {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
}
</style>
