<template>
  <v-select :model-value="approval?.allowed_decisions ?? []" :items="DECISIONS" label="Vor dem Aufruf fragen: erlaubte Entscheidungen" hint="Ohne Auswahl läuft das Werkzeug ohne Rückfrage" persistent-hint multiple chips clearable variant="outlined" @update:model-value="decide" />
  <v-text-field v-if="approval" :model-value="approval.description" label="Hinweis für die Entscheidung (optional)" variant="outlined" maxlength="1000" hide-details @update:model-value="emit('change', { ...approval, description: $event })" />
</template>

<script setup lang="ts">
import type { ApprovalDecision, ToolApproval } from '@/services/agentDefinitions'
import { DECISIONS } from './agentDefinition'

/** Human in the loop for one tool. */
const props = defineProps<{ approval?: ToolApproval }>()
const emit = defineEmits<{ change: [approval: ToolApproval | null] }>()
const decide = (decisions: ApprovalDecision[] | null) => emit('change', decisions?.length ? { description: props.approval?.description ?? '', allowed_decisions: decisions } : null)
</script>
