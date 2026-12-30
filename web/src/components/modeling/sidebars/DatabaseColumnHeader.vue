<template>
  <!-- The same look before and after the database exists. -->
  <span class="column-name">
    <v-icon v-if="primaryKey" icon="mdi-key-variant" size="14" title="Primary key" /> {{ name }}{{ nullable ? '' : ' *' }} <slot />
  </span>
  <span class="text-caption text-medium-emphasis">{{ type }}{{ reference ? ` → ${reference}` : '' }}</span>
</template>

<script setup lang="ts">
/** `type` is ready to be shown, `reference` is the table that a foreign key points to. */
defineProps<{ name: string; type: string; nullable: boolean; primaryKey: boolean; reference?: string }>()
</script>

<style scoped>
.column-name { white-space: nowrap; }
</style>
