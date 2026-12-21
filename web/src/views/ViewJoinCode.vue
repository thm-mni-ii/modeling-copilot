<template>
  <v-container class="py-8" max-width="1200">
    <h1 class="text-h4">Join a shared model</h1>
    <p class="text-medium-emphasis mb-6">Work together on a model that someone shares with you.</p>
    <JoinPanel autofocus />
  </v-container>
</template>

<script setup lang="ts">
import JoinPanel from '@/collab/sharing/JoinPanel.vue'
</script>
