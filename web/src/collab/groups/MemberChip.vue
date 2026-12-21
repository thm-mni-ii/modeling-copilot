<template>
  <!-- Wer noch nie da war, steht mit dem Namen aus der Liste da, blass und gestrichelt. Im Slot: was man mit der Person tun kann. -->
  <v-chip size="small" :class="{ 'member--new': !member.visited }" :variant="member.visited ? 'tonal' : 'outlined'" :prepend-icon="member.visited ? undefined : 'mdi-account-clock-outline'" :title="member.visited ? undefined : NEVER_VISITED">
    {{ member.name }}
    <slot />
  </v-chip>
</template>

<script setup lang="ts">
import type { GroupMember } from './groupRooms'

defineProps<{ member: GroupMember }>()

const NEVER_VISITED = "Hasn't opened the Modeling Copilot yet – the name is the one from the participant list"
</script>

<style scoped>
.member--new {
  border-style: dashed;
  opacity: 0.6;
}
</style>
