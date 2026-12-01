<template>
  <button
    type="button"
    class="column-resize"
    :class="{ 'column-resize--active': drag !== null }"
    role="separator"
    aria-orientation="vertical"
    :aria-label="`Resize ${label} column`"
    :aria-valuemin="minimum"
    :aria-valuemax="maximum"
    :aria-valuenow="position"
    :title="`Resize ${label} · Double-click to fit`"
    @pointerdown.stop="start"
    @pointermove="move"
    @pointerup="finish"
    @pointercancel="cancel"
    @lostpointercapture="cancel"
    @click.stop
    @dblclick.stop="emit('fit')"
    @keydown.left.stop.prevent="emit('commit', -12)"
    @keydown.right.stop.prevent="emit('commit', 12)"
    @keydown.enter.stop.prevent="emit('fit')"
  />
</template>

<script setup lang="ts">
import { shallowRef } from 'vue'

defineProps<{ label: string; position: number; minimum: number; maximum: number }>()
const emit = defineEmits<{ preview: [delta: number]; commit: [delta: number]; cancel: []; fit: [] }>()
const drag = shallowRef<{ pointerId: number; origin: number } | null>(null)

const start = (event: PointerEvent) => {
  if (event.button !== 0 || drag.value) return
  const handle = event.currentTarget as HTMLButtonElement
  handle.setPointerCapture(event.pointerId)
  drag.value = { pointerId: event.pointerId, origin: event.clientX }
}
const move = (event: PointerEvent) => {
  const start = drag.value
  if (start?.pointerId === event.pointerId) emit('preview', event.clientX - start.origin)
}
const finish = (event: PointerEvent) => {
  const start = drag.value
  if (start?.pointerId !== event.pointerId) return
  drag.value = null
  emit('commit', event.clientX - start.origin)
}
const cancel = (event: PointerEvent) => {
  if (drag.value?.pointerId !== event.pointerId) return
  drag.value = null
  emit('cancel')
}
</script>

<style scoped>
.column-resize {
  position: absolute;
  inset: 0 0 0 auto;
  z-index: 1;
  width: 10px;
  cursor: col-resize;
  touch-action: none;
  user-select: none;
}
.column-resize::after {
  position: absolute;
  inset: 18% 0 18% auto;
  width: 1px;
  background: rgba(var(--v-theme-on-surface), 0.2);
  content: '';
}
.column-resize:is(:hover, :focus-visible, .column-resize--active)::after {
  width: 2px;
  background: rgb(var(--v-theme-primary-dark));
}
</style>
