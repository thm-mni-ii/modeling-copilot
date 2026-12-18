<template>
  <div class="join-code">
    <div class="join-code__row">
      <div class="join-code__boxes" role="group" aria-label="Code">
        <input
          v-for="(_, index) in chars"
          :key="index"
          :ref="(element) => (boxes[index] = element as HTMLInputElement | null)"
          :value="chars[index]"
          class="join-code__box"
          :class="{ 'join-code__box--error': error }"
          type="text"
          inputmode="text"
          maxlength="1"
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          :aria-label="`Character ${index + 1} of ${chars.length}`"
          :disabled="busy"
          @input="type(index, $event)"
          @keydown="press(index, $event)"
          @paste.prevent="paste($event)"
          @focus="select($event)"
        />
      </div>
      <v-btn color="primary" :loading="busy" @click="join">Join</v-btn>
    </div>
    <div class="join-code__message" :class="{ 'join-code__message--error': error }" role="status">{{ error || '4 characters, letters and numbers' }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { joinByCode } from './shareModel'

const props = defineProps<{ autofocus?: boolean }>()
const router = useRouter()
// One box per character, as in the backend (CODE_LENGTH).
const chars = ref(['', '', '', ''])
const boxes = ref<(HTMLInputElement | null)[]>([])
const error = ref('')
const busy = ref(false)
const code = computed(() => chars.value.join(''))

const clean = (text: string) => text.replace(/[^A-Za-z0-9]/g, '').toUpperCase()
const focusBox = (index: number) => boxes.value[Math.min(Math.max(index, 0), chars.value.length - 1)]?.focus()

// A character typed in a box goes on to the next one; anything that is not a letter or number is dropped.
const type = (index: number, event: Event) => {
  const input = event.target as HTMLInputElement
  const [char = ''] = clean(input.value)
  chars.value[index] = char
  input.value = char
  error.value = ''
  if (char) focusBox(index + 1)
}

const press = (index: number, event: KeyboardEvent) => {
  if (event.key === 'Enter') void join()
  else if (event.key === 'Backspace' && !chars.value[index]) {
    // An empty box takes the character before it along.
    chars.value[Math.max(index - 1, 0)] = ''
    focusBox(index - 1)
  } else if (event.key === 'ArrowLeft') focusBox(index - 1)
  else if (event.key === 'ArrowRight') focusBox(index + 1)
}

// A pasted code fills all boxes from the first one, whichever box had the focus.
const paste = (event: ClipboardEvent) => {
  const text = clean(event.clipboardData?.getData('text') ?? '').slice(0, chars.value.length)
  chars.value = chars.value.map((_, index) => text[index] ?? '')
  error.value = ''
  focusBox(text.length)
}

const select = (event: FocusEvent) => (event.target as HTMLInputElement).select()

const join = async () => {
  if (code.value.length !== chars.value.length) {
    error.value = 'Enter the four characters of the code.'
    focusBox(code.value.length)
    return
  }
  busy.value = true
  try {
    await joinByCode(router, code.value)
  } catch (cause) {
    error.value = (cause as Error).message
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  if (props.autofocus) focusBox(0)
})
</script>

<style scoped>
.join-code__row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.join-code__boxes {
  display: flex;
  gap: 8px;
}

.join-code__box {
  width: 46px;
  height: 54px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.38);
  border-radius: 10px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  font-family: monospace;
  font-size: 24px;
  text-align: center;
  text-transform: uppercase;
}

.join-code__box:focus {
  border: 2px solid rgb(var(--v-theme-primary));
  outline: none;
}

.join-code__box--error {
  border-color: rgb(var(--v-theme-error));
}

.join-code__message {
  margin-top: 6px;
  font-size: 12px;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

.join-code__message--error {
  color: rgb(var(--v-theme-error));
}
</style>
