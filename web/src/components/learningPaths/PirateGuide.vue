<template>
  <section class="pirate-guide" :class="`pirate-guide--${placement}`" aria-label="Pirat">
    <PulsePirateArt class="guide-pirate" :pose="pose" />
    <div v-if="shown" class="guide-bubble" :class="`guide-bubble--${tone.name}`" @pointerdown.stop @click.stop @wheel.stop>
      <header class="guide-header">
        <span v-if="tone.label" class="guide-tone"><v-icon :icon="tone.icon" size="16" />{{ tone.label }}</span>
        <v-spacer />
        <v-btn icon="mdi-chevron-left" size="x-small" variant="text" :disabled="index <= 0" aria-label="Vorherige Sprechblase" title="Vorherige Sprechblase" @click="browse(index - 1)" />
        <span class="guide-count">{{ index + 1 }} / {{ guide.steps.value.length }}</span>
        <v-btn icon="mdi-chevron-right" size="x-small" variant="text" :disabled="index >= currentIndex" aria-label="Nächste Sprechblase" title="Nächste Sprechblase" @click="browse(index + 1)" />
        <v-btn :icon="placement === 'float' ? 'mdi-dock-bottom' : 'mdi-message-outline'" size="x-small" variant="text" :aria-label="placementLabel" :title="placementLabel" @click="emit('update:placement', placement === 'float' ? 'footer' : 'float')" />
      </header>

      <!-- eslint-disable vue/no-v-html -- safeHtml only keeps what the task editor's schema allows -->
      <div class="guide-body" aria-live="polite" @dragstart="writeTaskElementDragData">
        <div v-if="guide.praising.value && !reviewing" class="guide-praise" v-html="safeHtml(guide.praise.value)" />
        <template v-else>
          <div v-html="safeHtml(shown.html)" />
          <div v-if="reviewing && shown.success" class="mt-2" v-html="safeHtml(shown.success)" />
          <div v-if="shown.hint && shown.hintShown" class="guide-note guide-note--tip">
            <v-icon icon="mdi-lightbulb-on-outline" size="18" />
            <div v-html="safeHtml(shown.hint)" />
          </div>
        </template>
        <template v-if="!reviewing">
          <div v-if="guide.message.value" class="guide-note" :class="`guide-note--${guide.message.value.tone}`">
            <v-icon :icon="TONES[guide.message.value.tone].icon" size="18" />
            <div>{{ guide.message.value.text }}</div>
          </div>
          <div v-if="guide.offline.value" class="guide-note guide-note--attention">
            <v-icon icon="mdi-connection" size="18" />
            <div>Ich kann dein Modell gerade nicht prüfen. Ich versuche es gleich von selbst noch einmal, dein Stand bleibt erhalten.</div>
          </div>
          <div v-if="guide.error.value" class="guide-note guide-note--attention"><v-icon icon="mdi-alert-outline" size="18" /><div>{{ guide.error.value }}</div></div>
        </template>
      </div>
      <!-- eslint-enable vue/no-v-html -->

      <footer class="guide-actions">
        <span v-if="!reviewing && guide.checking.value" class="guide-checking" role="status"><v-progress-circular indeterminate size="14" width="2" />{{ guide.slow.value ? 'Ich schaue noch …' : 'Ich schaue mal …' }}</span>
        <v-spacer />
        <v-btn v-if="reviewing" size="small" variant="tonal" @click="browse(currentIndex)">Zurück zum aktuellen Schritt</v-btn>
        <v-btn v-else-if="guide.praising.value && guide.waitsForLearner.value" size="small" variant="flat" color="primary" @click="guide.advance">Weiter</v-btn>
        <template v-else-if="!guide.praising.value">
          <v-btn v-if="shown.hint && !shown.hintShown" size="small" :variant="guide.offerHint.value ? 'tonal' : 'text'" prepend-icon="mdi-lightbulb-on-outline" :loading="guide.busy.value" @click="guide.act('hint')">Tipp</v-btn>
          <v-btn v-if="shown.trigger === 'auto'" size="small" variant="tonal" :disabled="guide.checking.value" @click="guide.check">Prüfen</v-btn>
          <v-btn v-else size="small" variant="flat" color="primary" :loading="guide.busy.value || completing" @click="confirm">{{ shown.button }}</v-btn>
        </template>
      </footer>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { generateHTML, generateJSON } from '@tiptap/core'
import { createTaskEditorExtensions, writeTaskElementDragData } from '@/components/tasks/taskEditorExtensions'
import type { GuideTone } from '@/services/learningPaths'
import type { PirateGuide } from '@/composables/usePirateGuide'
import PulsePirateArt from './PulsePirateArt.vue'

const props = defineProps<{ guide: PirateGuide; placement: 'float' | 'footer'; completing: boolean }>()
const emit = defineEmits<{ 'update:placement': [placement: 'float' | 'footer']; finished: [] }>()

const TONES: Record<GuideTone, { label: string; icon: string }> = {
  normal: { label: '', icon: '' },
  note: { label: 'Hinweis', icon: 'mdi-information-outline' },
  tip: { label: 'Tipp', icon: 'mdi-lightbulb-on-outline' },
  important: { label: 'Wichtig', icon: 'mdi-star-outline' },
  attention: { label: 'Achtung', icon: 'mdi-alert-outline' }
}
const extensions = createTaskEditorExtensions()
const safeHtml = (html: string) => generateHTML(generateJSON(html, extensions), extensions)

const currentIndex = computed(() => props.guide.steps.value.findIndex((step) => step.id === props.guide.step.value?.id))
const browsed = ref<number | null>(null)
const index = computed(() => browsed.value ?? currentIndex.value)
const reviewing = computed(() => index.value !== currentIndex.value)
const shown = computed(() => props.guide.steps.value[index.value] ?? null)
const browse = (target: number) => { browsed.value = target === currentIndex.value ? null : target }
watch([currentIndex, () => props.guide.praise.value], () => { browsed.value = null })

const tone = computed(() => {
  const name: GuideTone = reviewing.value || !props.guide.praising.value ? shown.value?.tone ?? 'normal' : 'normal'
  return { name, ...TONES[name] }
})
const pose = computed(() => {
  if (reviewing.value) return 'peek'
  if (props.guide.praising.value) return 'joy'
  return props.guide.checking.value || props.guide.message.value ? 'listen' : 'invite'
})
const placementLabel = computed(() => props.placement === 'float' ? 'Pirat in die Fußleiste setzen' : 'Pirat über die Zeichenfläche setzen')
const confirm = async () => {
  const last = currentIndex.value === props.guide.steps.value.length - 1
  // After a failed completion the last step is already acknowledged.
  if (shown.value?.done || (await props.guide.act('acknowledge') && last)) emit('finished')
}
</script>

<style scoped>
.pirate-guide { display: flex; align-items: flex-end; gap: 14px; min-width: 0; }
.guide-pirate { flex: none; width: 84px; height: 84px; }
.guide-bubble { --guide-tone: rgb(var(--v-theme-medium-gray)); position: relative; display: flex; flex-direction: column; flex: 1; min-width: 0; border: 1px solid rgba(var(--v-theme-on-surface), 0.18); border-left: 4px solid var(--guide-tone); border-radius: 12px; background: rgb(var(--v-theme-surface)); }
.guide-bubble::before { content: ''; position: absolute; left: -9px; bottom: 26px; width: 12px; height: 12px; background: rgb(var(--v-theme-surface)); border-left: 4px solid var(--guide-tone); border-bottom: 4px solid var(--guide-tone); transform: rotate(45deg); }
.pirate-guide--float { width: min(680px, 100%); height: 100%; }
.pirate-guide--float .guide-bubble { max-height: 100%; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.18); pointer-events: auto; }
.pirate-guide--footer { padding: 4px 8px; border: 1px solid #ddd; border-radius: 4px; }
.pirate-guide--footer .guide-bubble { max-height: 34vh; }
.guide-bubble--note { --guide-tone: #1565c0; }
.guide-bubble--tip { --guide-tone: #2e7d32; }
.guide-bubble--important { --guide-tone: #6a1b9a; }
.guide-bubble--attention { --guide-tone: #b85c00; }
.guide-header { display: flex; align-items: center; gap: 2px; padding: 4px 6px 0 14px; }
.guide-tone { display: flex; align-items: center; gap: 4px; color: var(--guide-tone); font-size: 13px; font-weight: 700; }
.guide-count { min-width: 44px; text-align: center; font-size: 12px; color: rgb(var(--v-theme-medium-gray)); font-variant-numeric: tabular-nums; }
.guide-body { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 2px 16px 4px; font-size: 15px; line-height: 1.5; }
.guide-body :deep(p) { margin: 0 0 6px; }
.guide-body :deep(p:last-child) { margin-bottom: 0; }
.guide-body :deep(mark) { border-radius: 6px; }
.guide-body :deep(.task-element-mark) { display: inline-block; padding: 0 8px; border: 1px solid rgba(0, 0, 0, 0.45); border-radius: 6px; color: #212121; font-weight: 600; cursor: grab; }
.guide-body :deep(.task-element-mark:active) { cursor: grabbing; }
.guide-praise { font-weight: 600; }
.guide-note { --guide-note: #1565c0; display: flex; align-items: flex-start; gap: 8px; margin-top: 8px; padding: 6px 10px; border-left: 3px solid var(--guide-note); border-radius: 4px; background: color-mix(in srgb, var(--guide-note) 8%, transparent); }
.guide-note > .v-icon { margin-top: 2px; color: var(--guide-note); }
.guide-note--tip { --guide-note: #2e7d32; }
.guide-note--attention { --guide-note: #b85c00; }
.guide-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-height: 40px; padding: 2px 10px 8px 16px; }
.guide-checking { display: flex; align-items: center; gap: 8px; font-size: 13px; color: rgb(var(--v-theme-medium-gray)); }
@media (max-width: 1100px) { .guide-pirate { width: 56px; height: 56px; } }
</style>
