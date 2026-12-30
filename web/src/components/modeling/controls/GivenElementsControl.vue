<template>
  <div class="given-elements">
    <v-menu location="bottom end" :close-on-content-click="false">
      <template #activator="{ props: menuProps }">
        <v-btn v-bind="menuProps" size="small" variant="flat" color="surface" class="given-elements__button" prepend-icon="mdi-vector-square" append-icon="mdi-chevron-down">Vorgabe<template v-if="altered">: {{ altered }} geändert</template></v-btn>
      </template>
      <v-card max-width="340">
        <v-card-text class="pb-2">
          <p class="mb-2">{{ isProtected ? 'Ein Teil des Modells ist vorgegeben. Du kannst ihn verschieben und verbinden, aber nicht ändern oder löschen.' : 'Ein Teil des Modells ist vorgegeben. Du kannst ihn ändern und löschen.' }}</p>
          <v-switch v-model="visible" label="Vorgabe markieren" density="compact" color="primary" hide-details />
          <ul v-if="visible" class="given-elements__legend">
            <li><span class="given-elements__sample" />unverändert</li>
            <li v-if="!isProtected"><span class="given-elements__sample given-elements__sample--changed" />von dir geändert</li>
          </ul>
        </v-card-text>
        <v-card-actions v-if="!isProtected">
          <v-btn prepend-icon="mdi-restore" :disabled="!altered || disabled" @click="confirming = true">Vorgabe wiederherstellen</v-btn>
        </v-card-actions>
      </v-card>
    </v-menu>
    <v-dialog v-model="confirming" max-width="460">
      <v-card title="Vorgabe wiederherstellen?">
        <v-card-text>Geänderte und gelöschte Teile der Vorgabe kommen in ihrem ursprünglichen Zustand zurück ({{ altered }}). Was du selbst gezeichnet hast, bleibt.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="confirming = false">Abbrechen</v-btn><v-btn color="primary" @click="restore">Wiederherstellen</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

/** `altered`: given objects that were changed or deleted. */
defineProps<{ isProtected: boolean; altered: number; disabled?: boolean }>()
const visible = defineModel<boolean>('visible', { required: true })
const emit = defineEmits<{ restore: [] }>()
const confirming = ref(false)
const restore = () => {
  confirming.value = false
  emit('restore')
}
</script>

<style scoped>
.given-elements__button { border: 1px solid rgba(var(--v-theme-on-surface), 0.2); text-transform: none; letter-spacing: normal; }
.given-elements__legend { padding: 0; list-style: none; }
.given-elements__legend li { display: flex; align-items: center; gap: 8px; margin-top: 4px; }
/* Same colors and strokes as GIVEN_COLORS in DrawingCanvas.vue. */
.given-elements__sample { width: 28px; height: 16px; border: 2px dashed #546e7a; }
.given-elements__sample--changed { border: 2px solid #6a1b9a; }
</style>
