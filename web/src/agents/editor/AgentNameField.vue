<template>
  <v-text-field v-model="text" :label="label ?? 'Name'" :hint="hint ?? 'Das Modell ruft den Eintrag unter diesem Namen auf: Kleinbuchstaben, Ziffern und Bindestriche'" persistent-hint variant="outlined" maxlength="40" :error-messages="error" @change="commit" />
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { slug } from './agentDefinition'

/** Commits a valid, unused name when the field is left, so that references change only once. */
const props = defineProps<{ name: string; taken: string[]; separator?: '-' | '_'; label?: string; hint?: string }>()
const emit = defineEmits<{ rename: [name: string] }>()
const text = ref(props.name)
const error = ref('')
watch(() => props.name, (name) => (text.value = name))

const commit = () => {
  const name = slug(text.value, 40, props.separator)
  error.value = !name ? 'Der Name braucht mindestens einen Buchstaben.' : name !== props.name && props.taken.includes(name) ? `„${name}“ gibt es schon.` : ''
  if (error.value) return
  text.value = name
  emit('rename', name)
}
</script>
