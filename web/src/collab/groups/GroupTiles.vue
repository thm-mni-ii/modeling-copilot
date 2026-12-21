<template>
  <!-- „Group models": je Gruppe oben Name und Mitglieder, darunter eine Kachel je Modell zum Beitreten. `first`: hier zeigt die Tour. -->
  <div class="d-flex flex-column ga-3 pa-3">
    <div v-for="({ room, models, members }, row) in rooms" :key="room._id" class="group" :data-tour="first && row === 0 ? 'group-models-table' : undefined">
      <div class="group__head d-flex flex-wrap align-center justify-space-between ga-2">
        <span class="font-weight-medium">{{ room.name }}</span>
        <span class="d-flex flex-wrap ga-1">
          <MemberChip v-for="member in members" :key="member.id" :member="member" />
        </span>
      </div>
      <div v-if="models.length" class="tiles">
        <div v-for="(model, position) in models" :key="model.workpiece._id" class="tile" :class="{ 'tile--active': model.people.length }">
          <div class="text-body-2 font-weight-medium">{{ model.task ?? model.workpiece.name }}</div>
          <div class="d-flex flex-wrap align-center ga-1">
            <v-chip v-for="name in model.people" :key="name" size="small" color="primary" variant="tonal" prepend-icon="mdi-account-outline">{{ name }}</v-chip>
            <span v-if="!model.people.length" class="text-caption text-medium-emphasis">Nobody there now</span>
          </div>
          <v-btn block class="mt-auto" size="small" color="primary" :aria-label="`Join ${model.task ?? model.workpiece.name} in ${room.name}`" :data-tour="first && row === 0 && position === 0 ? 'group-models-open' : undefined" @click="openFromRoom(room, model.workpiece)">Join</v-btn>
        </div>
      </div>
      <p v-else class="text-medium-emphasis text-body-2 pa-3 mb-0">No models yet</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useCollabConnection } from '@/collab/connection/useCollabConnection'
import MemberChip from './MemberChip.vue'
import type { GroupRoom } from './groupRooms'

defineProps<{ rooms: GroupRoom[]; first?: boolean }>()

const { openFromRoom } = useCollabConnection()
</script>

<style scoped>
.group {
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
}

.group__head {
  padding: 8px 12px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 8px;
  padding: 12px;
}

.tile {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
}

/* Somebody is in the model right now. */
.tile--active {
  border-color: rgb(var(--v-theme-primary));
}
</style>
