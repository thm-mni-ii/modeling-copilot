<template>
  <v-container max-width="1100" class="py-8">
    <div class="d-flex align-center flex-wrap ga-3 mb-5">
      <h1 class="text-h4">Agenten</h1>
      <v-spacer />
      <v-switch v-model="showArchived" label="Archivierte anzeigen" color="primary" density="compact" hide-details />
      <v-btn color="primary" @click="openCreate()">Agent erstellen</v-btn>
      <v-btn to="/agents/tools">Werkzeuge</v-btn>
      <v-btn :loading="loading" @click="load">Aktualisieren</v-btn>
    </div>
    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>
    <v-progress-linear v-if="loading" indeterminate />
    <v-card v-for="agent in shown" :key="agent.id" variant="outlined" class="mb-3 pa-4">
      <div class="d-flex align-center flex-wrap ga-3">
        <v-icon :icon="kindOf(agent.draft.kind).icon" color="primary-dark" />
        <strong>{{ agent.draft.title || agent.id }}</strong>
        <v-chip size="small">{{ kindOf(agent.draft.kind).title }}</v-chip>
        <v-chip v-if="agent.archived" size="small">Archiviert</v-chip>
        <v-chip v-else size="small" :color="agent.active_version ? 'success' : undefined">{{ agent.active_version ? `Veröffentlicht: Version ${agent.active_version}` : 'Nicht veröffentlicht' }}</v-chip>
        <v-chip v-if="agent.active_version && agent.unpublished_changes" size="small">Geänderter Entwurf</v-chip>
        <v-chip v-if="agent.issues.length" size="small" color="warning">{{ agent.issues.length }} offene {{ agent.issues.length === 1 ? 'Angabe' : 'Angaben' }}</v-chip>
        <v-spacer />
        <v-btn :to="`/agents/${agent.id}/edit`">Bearbeiten</v-btn>
        <v-btn @click="openCreate(agent)">Kopieren</v-btn>
        <v-btn :loading="archiving === agent.id" @click="toggleArchived(agent)">{{ agent.archived ? 'Wiederherstellen' : 'Archivieren' }}</v-btn>
      </div>
      <p v-if="agent.draft.description" class="text-body-2 mt-2">{{ agent.draft.description }}</p>
      <p class="text-caption text-medium-emphasis mt-1">Geändert: {{ new Date(agent.updated_at).toLocaleString('de-DE') }}</p>
    </v-card>
    <v-alert v-if="!loading && !error && !shown.length" type="info" variant="tonal">Noch keine Agenten vorhanden.</v-alert>

    <v-dialog v-model="createDialog" max-width="560" :persistent="creating">
      <v-card :title="source ? `„${source.draft.title || source.id}“ kopieren` : 'Agent erstellen'">
        <v-form @submit.prevent="create">
          <v-card-text>
            <v-text-field v-model="title" label="Titel" variant="outlined" maxlength="120" autofocus :error-messages="createError" />
            <ChoiceCards v-if="!source" v-model="kind" :choices="AGENT_KINDS" :busy="creating" />
          </v-card-text>
          <v-card-actions><v-btn :disabled="creating" @click="createDialog = false">Abbrechen</v-btn><v-spacer /><v-btn type="submit" color="primary" variant="flat" :loading="creating" :disabled="slug(title).length < 2">Erstellen</v-btn></v-card-actions>
        </v-form>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import ChoiceCards from '@/collab/sharing/ChoiceCards.vue'
import { AGENT_KINDS, freeName, kindOf, slug } from '@/agents/editor/agentDefinition'
import { notifyError } from '@/composables/useNotifications'
import agentDefinitions, { type AgentDefinitionDetail, type AgentKind } from '@/services/agentDefinitions'
import { agentErrorMessage } from '@/services/agents'

const router = useRouter()
const agents = ref<AgentDefinitionDetail[]>([])
const showArchived = ref(false)
const loading = ref(false)
const error = ref('')
const archiving = ref<string | null>(null)
const shown = computed(() => agents.value.filter((agent) => showArchived.value || !agent.archived))

const createDialog = ref(false)
const creating = ref(false)
const createError = ref('')
const title = ref('')
const kind = ref<AgentKind>('agent')
const source = ref<AgentDefinitionDetail | null>(null)

const load = async () => {
  loading.value = true
  error.value = ''
  try {
    agents.value = (await agentDefinitions.list()).data
  } catch (cause) {
    error.value = agentErrorMessage(cause)
  } finally {
    loading.value = false
  }
}

const openCreate = (from: AgentDefinitionDetail | null = null) => {
  source.value = from
  title.value = from ? `${from.draft.title} (Kopie)` : ''
  kind.value = 'agent'
  createError.value = ''
  createDialog.value = true
}

const create = async () => {
  if (creating.value || slug(title.value).length < 2) return
  creating.value = true
  createError.value = ''
  try {
    const id = freeName(slug(title.value, 50), agents.value.map((agent) => agent.id))
    const { data } = await agentDefinitions.create(source.value ? { ...source.value.draft, id, title: title.value } : { id, title: title.value, kind: kind.value })
    await router.push(`/agents/${data.id}/edit`)
  } catch (cause) {
    createError.value = agentErrorMessage(cause)
  } finally {
    creating.value = false
  }
}

const toggleArchived = async (agent: AgentDefinitionDetail) => {
  archiving.value = agent.id
  try {
    const { data } = await agentDefinitions.archive(agent.id, !agent.archived, agent.revision)
    agents.value = agents.value.map((entry) => (entry.id === data.id ? data : entry))
  } catch (cause) {
    notifyError(agentErrorMessage(cause))
  } finally {
    archiving.value = null
  }
}

onMounted(load)
</script>
