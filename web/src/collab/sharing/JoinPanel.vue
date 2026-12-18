<template>
  <div class="join-panel">
    <v-card variant="outlined" class="join-panel__card">
      <div class="text-body-2 text-medium-emphasis mb-3">Code from your host</div>
      <JoinWithCode :autofocus="autofocus" />
    </v-card>
    <v-card variant="outlined" class="join-panel__card">
      <div v-for="entry in help" :key="entry.question" class="join-panel__help">
        <div class="text-body-2 font-weight-medium">{{ entry.question }}</div>
        <div class="text-body-2 text-medium-emphasis">{{ entry.answer }}</div>
      </div>
    </v-card>
  </div>
</template>

<script setup lang="ts">
import JoinWithCode from './JoinWithCode.vue'

defineProps<{ autofocus?: boolean }>()

const help = [
  { question: 'Where do I get the code?', answer: 'The person who shares the model sees it in their share dialog and can read it out or show it on screen.' },
  { question: 'I have a link instead', answer: "Open the link directly. You don't need a code." }
]
</script>

<style scoped>
.join-panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
}

.join-panel__card {
  padding: 24px;
  border-color: rgba(var(--v-theme-dark-gray), 0.18);
}

.join-panel__help + .join-panel__help {
  margin-top: 16px;
}

@media (max-width: 719px) {
  .join-panel {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
