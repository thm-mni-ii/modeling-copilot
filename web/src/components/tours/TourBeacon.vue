<template>
  <!-- Pulsing hint for a tour that is neither completed nor skipped; a new tour version brings it back. -->
  <button v-if="info?.pending && info.available && !busy" type="button" class="tour-beacon" :title="`New here? ${info.title}`" :aria-label="`Start tour ${info.number ?? ''}: ${info.title}`" @click.stop="start" @keydown.stop>
    <span aria-hidden="true">{{ info.number ?? '?' }}</span>
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useTours } from '@/composables/useTours'

const props = defineProps<{ tourId: string }>()
const { tours, start: startTour } = useTours()
const info = computed(() => tours.value.find((tour) => tour.id === props.tourId))
const busy = computed(() => tours.value.some((tour) => tour.active || tour.starting))
const start = () => startTour(props.tourId)
</script>

<style scoped>
.tour-beacon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  flex: 0 0 18px;
  border-radius: 50%;
  background: rgb(var(--v-theme-info));
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
  cursor: pointer;
  z-index: 5;
  animation: tour-beacon-pulse 1.8s ease-out infinite;
}
.tour-beacon:focus-visible {
  outline: 2px solid rgb(var(--v-theme-on-surface));
  outline-offset: 2px;
}
@keyframes tour-beacon-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(var(--v-theme-info), 0.6);
  }
  70%,
  100% {
    box-shadow: 0 0 0 8px rgba(var(--v-theme-info), 0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .tour-beacon {
    animation: none;
    box-shadow: 0 0 0 3px rgba(var(--v-theme-info), 0.3);
  }
}
</style>
