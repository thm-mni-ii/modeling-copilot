<template>
  <template v-if="modelId">
    <DatabaseGenerationSidebar v-if="showsWorkflow" :model-id="modelId" @leave="showsWorkflow = false" />
    <UserTestRun v-else :key="modelId" :model-id="modelId" @leave="showsWorkflow = true" />
  </template>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import DatabaseGenerationSidebar from './DatabaseGenerationSidebar.vue'
import UserTestRun from './UserTestRun.vue'

defineProps<{ modelId: string | null }>()
/** Every step of the workflow with its result, instead of the guided run. */
const showsWorkflow = ref(false)
</script>
