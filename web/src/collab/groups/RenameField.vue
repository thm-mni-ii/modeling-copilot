<template>
  <!-- Ersetzt einen Namen, solange er geändert wird: Enter oder Haken speichert, Escape oder Kreuz bricht ab. -->
  <span class="rename" @keydown.esc.stop="emit('close')">
    <v-text-field v-model="value" autofocus single-line hide-details density="compact" variant="outlined" color="primary" :aria-label="label" :disabled="busy" class="rename__field" @keydown.enter="save" />
    <v-btn icon="mdi-check" size="x-small" variant="text" color="primary" aria-label="Save name" :loading="busy" :disabled="!value.trim()" @click="save" />
    <v-btn icon="mdi-close" size="x-small" variant="text" aria-label="Cancel" :disabled="busy" @click="emit('close')" />
  </span>
</template>

<script setup lang="ts">
import { ref } from 'vue'

/** `save`: the new name, only when it differs; the owner sends it and closes the field when it worked. */
const props = defineProps<{ name: string; label: string; busy?: boolean }>()
const emit = defineEmits<{ save: [string]; close: [] }>()

const value = ref(props.name)
const save = () => {
  const name = value.value.trim()
  if (!name) return
  if (name === props.name) emit('close')
  else emit('save', name)
}
</script>

<style scoped>
.rename {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.rename__field {
  min-width: 200px;
  max-width: 320px;
}
</style>
