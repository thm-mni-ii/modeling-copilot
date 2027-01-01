<template>
  <ul class="tool-list">
    <li v-for="tool in tools" :key="tool.name">
      <strong>{{ tool.title }}</strong> <code>{{ tool.name }}</code>
      <div class="text-body-2 text-medium-emphasis">{{ tool.summary }}</div>
    </li>
    <li v-if="!tools.length" class="text-body-2 text-medium-emphasis">Keine Werkzeuge</li>
  </ul>
</template>

<script setup lang="ts">
defineProps<{ tools: { name: string; title: string; summary: string }[] }>()
</script>

<style scoped>
.tool-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px 24px;
  margin-top: 12px;
  padding: 0;
  list-style: none;
}

.tool-list li {
  min-width: 0;
  overflow-wrap: anywhere;
}

.tool-list code {
  font-size: 0.72rem;
  opacity: 0.7;
}
</style>
