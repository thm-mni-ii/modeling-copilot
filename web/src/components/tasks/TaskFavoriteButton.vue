<template>
  <v-btn :icon="favorite ? 'mdi-star' : 'mdi-star-outline'" size="small" variant="text" :color="favorite ? 'primary-dark' : undefined" :aria-pressed="favorite" :title="actionLabel" :aria-label="`${actionLabel}: ${itemName}`" @click.stop="emit('toggle')" />
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ favorite: boolean; itemName: string }>()
const emit = defineEmits<{ toggle: [] }>()
const actionLabel = computed(() => props.favorite ? 'Remove from favorites' : 'Add to favorites')
</script>
