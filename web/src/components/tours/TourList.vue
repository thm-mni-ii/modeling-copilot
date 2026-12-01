<template>
  <slot name="trigger" :toggle="toggle" :open="open" :done="doneCount" :total="list.length" :pending-count="pendingCount">
    <v-btn v-bind="$attrs" :variant="highlighted ? 'tonal' : 'text'" :color="highlighted ? 'info' : undefined" :class="{ 'tour-trigger--open': highlighted }" size="small" :title="label" :aria-label="highlighted ? `${label} (${doneCount}/${list.length})` : label" :aria-expanded="open" @click="toggle">
      <TourBadge v-if="showBadge" :tour-ids="tourIds"
        ><v-icon>{{ icon }}</v-icon></TourBadge
      >
      <v-icon v-else>{{ icon }}</v-icon>
    </v-btn>
  </slot>
  <Teleport to="body">
    <aside v-if="open" v-bind="$attrs" class="tour-list" :class="`tour-theme--${theme}`" :aria-label="title">
      <header class="tour-list-header">
        <strong>{{ title }}</strong>
        <p v-if="subtitle">{{ subtitle }}</p>
        <button type="button" class="tour-list-close" :aria-label="texts.collapse" @click="open = false">×</button>
        <div class="tour-list-progress">
          <progress :value="doneCount" :max="list.length || 1" :aria-label="texts.progress" />
          <span>{{ doneCount }}/{{ list.length }}</span>
        </div>
      </header>
      <!-- One clickable row per tour; only a finished tour is marked. -->
      <div class="tour-list-body">
        <template v-for="tour in list" :key="tour.id">
          <button type="button" class="tour-list-row" :disabled="!tour.available || tour.starting || tour.active" @click="startTour(tour.id)">
            <span v-if="tour.number && tour.status !== 'completed'" class="tour-list-row-number">{{ tour.number }}</span>
            <v-icon v-else size="20" class="tour-list-row-icon" :class="{ 'tour-list-row-icon--done': tour.status === 'completed' }">{{ tour.status === 'completed' ? 'mdi-check-circle' : 'mdi-play-circle-outline' }}</v-icon>
            <span class="tour-list-row-text">
              <strong>{{ tour.title }}</strong>
              <span>{{ tour.reason || tour.description }}</span>
            </span>
          </button>
          <v-alert v-if="tour.error" type="error" density="compact" variant="tonal" class="mx-2 mb-1">{{ tour.error }}</v-alert>
        </template>
      </div>
    </aside>
    <div v-if="showToggleBar && barVisible" v-bind="$attrs" class="tour-list-toggle" :class="`tour-theme--${theme}`">
      <button type="button" :aria-expanded="open" @click="toggle">
        {{ title }} <span>{{ doneCount }}/{{ list.length }}</span> <v-icon size="16">{{ open ? 'mdi-chevron-down' : 'mdi-chevron-up' }}</v-icon>
      </button>
      <button type="button" class="tour-list-hide" :aria-label="texts.hide" @click="hideBar">×</button>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onScopeDispose, ref } from 'vue'
import TourBadge from './TourBadge.vue'
import { useTours } from '@/composables/useTours'
import type { TourEvent } from '@/tours/types'

// Checkliste der Touren einer Seite: Inhalt über die Touren und Props, Aussehen über `theme`. Trigger über den Slot ersetzbar.
// `clean` ist das grüne Standard-Design, `journey` das Gamification-Design der Schatzreise.
defineOptions({ inheritAttrs: false })
const props = withDefaults(defineProps<{ tourIds?: string[]; title?: string; subtitle?: string; icon?: string; label?: string; showBadge?: boolean; showToggleBar?: boolean; locale?: 'de' | 'en'; theme?: 'clean' | 'journey'; highlightIncomplete?: boolean }>(), {
  locale: 'de',
  theme: 'clean',
  title: 'Neue Funktionen entdecken',
  subtitle: '',
  icon: 'mdi-help-circle-outline',
  label: 'Touren öffnen',
  showBadge: true,
  showToggleBar: false
})
const emit = defineEmits<{
  start: [event: Extract<TourEvent, { type: 'start' }>]
  step: [event: Extract<TourEvent, { type: 'step' }>]
  completed: [event: Extract<TourEvent, { type: 'completed' }>]
  skipped: [event: Extract<TourEvent, { type: 'skipped' }>]
  unavailable: [event: Extract<TourEvent, { type: 'unavailable' }>]
}>()

const TEXTS = {
  de: { collapse: 'Liste zuklappen', progress: 'Fortschritt', hide: 'Ausblenden' },
  en: { collapse: 'Collapse list', progress: 'Progress', hide: 'Hide' }
}
const texts = computed(() => TEXTS[props.locale])
const { tours, start, opened, on } = useTours()
const open = ref(false)
const barVisible = ref(false)
const list = computed(() => tours.value.filter((tour) => !props.tourIds || props.tourIds.includes(tour.id)))
const doneCount = computed(() => list.value.filter((tour) => tour.status === 'completed').length)
// Stays marked until every tour is completed; a new tour or tour version marks the button again.
const highlighted = computed(() => props.highlightIncomplete && list.value.some((tour) => tour.loaded && tour.status !== 'completed'))
const pendingCount = computed(() => list.value.filter((tour) => tour.pending).length)

const toggle = () => {
  barVisible.value = true
  open.value = !open.value
  if (open.value) list.value.forEach((tour) => void opened(tour.id))
}
/** Opens the list, e.g. after a tour that was started elsewhere on the page. */
const show = () => {
  if (!open.value) toggle()
}
defineExpose({ show })
const hideBar = () => {
  open.value = false
  barVisible.value = false
}
const startTour = (id: string) => {
  open.value = false
  void start(id)
}

// Ereignisse der angezeigten Touren als Vue-Emits weiterreichen.
const off = on((event) => {
  if (props.tourIds && !props.tourIds.includes(event.tourId)) return
  emit(event.type as 'start', event as never)
})
onScopeDispose(off)
</script>

<style src="./tourThemes.css"></style>

<style scoped>
/* The header with the progress stays in place; only the tours scroll. */
.tour-list {
  position: fixed;
  right: 20px;
  bottom: 76px;
  z-index: 2400;
  display: flex;
  flex-direction: column;
  width: min(320px, calc(100vw - 32px));
  max-height: min(400px, calc(100vh - 160px));
  overflow: hidden;
  border: var(--tour-border-width) solid var(--tour-accent);
  border-radius: 14px;
  background: var(--tour-bg);
  color: var(--tour-text);
  box-shadow: 0 5px 16px rgb(0 0 0 / 25%);
}
.tour-list-header {
  position: relative;
  flex-shrink: 0;
  padding: 10px 14px;
  background: var(--tour-header-bg);
  border-bottom: var(--tour-border-width) solid var(--tour-border);
}
.tour-list-header strong {
  display: block;
  padding-right: 24px;
  font-size: 0.95rem;
}
.tour-list-header p {
  margin: 4px 0 0;
  font-size: 0.8rem;
  line-height: 1.4;
}
.tour-list-close {
  position: absolute;
  top: 4px;
  right: 12px;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font-size: 1.4rem;
}
.tour-list-progress {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.8rem;
}
.tour-list-progress progress {
  flex: 1;
  height: 6px;
  accent-color: var(--tour-accent);
}
.tour-list-body {
  min-height: 0;
  overflow-y: auto;
  padding: 4px;
}
.tour-list-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 10px;
  border-radius: 8px;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.tour-list-row:hover:not(:disabled),
.tour-list-row:focus-visible {
  background: color-mix(in srgb, var(--tour-accent) 12%, transparent);
}
.tour-list-row:disabled {
  opacity: 0.55;
  cursor: default;
}
.tour-list-row-number {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 20px;
  height: 20px;
  border: 2px solid var(--tour-accent);
  border-radius: 50%;
  font-size: 0.7rem;
  font-weight: 700;
}
.tour-trigger--open {
  animation: tour-trigger-pulse 2.4s ease-out infinite;
}
@keyframes tour-trigger-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(var(--v-theme-info), 0.6);
  }
  60%,
  100% {
    box-shadow: 0 0 0 8px rgba(var(--v-theme-info), 0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .tour-trigger--open {
    animation: none;
    box-shadow: 0 0 0 2px rgba(var(--v-theme-info), 0.4);
  }
}
.tour-list-row-icon {
  color: var(--tour-accent);
}
.tour-list-row-icon--done {
  color: rgb(var(--v-theme-success));
}
.tour-list-row-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.tour-list-row-text strong {
  font-size: 0.85rem;
}
.tour-list-row-text span {
  font-size: 0.75rem;
  line-height: 1.35;
  opacity: 0.7;
}
.tour-list-toggle {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 2400;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border: 2px solid var(--tour-accent);
  border-radius: 10px;
  background: var(--tour-header-bg);
  color: var(--tour-text);
  box-shadow: 0 4px 10px rgb(0 0 0 / 20%);
  font-weight: 600;
}
.tour-list-toggle button {
  display: flex;
  align-items: center;
  gap: 8px;
  color: inherit;
  cursor: pointer;
}
.tour-list-hide {
  font-size: 1.25rem;
  line-height: 1;
}
.tour-list-toggle span {
  padding: 1px 5px;
  border-radius: 8px;
  background: var(--tour-accent);
  color: var(--tour-accent-text);
  font-size: 0.75rem;
}
@media (max-width: 480px) {
  .tour-list,
  .tour-list-toggle {
    right: 16px;
  }
}
</style>
