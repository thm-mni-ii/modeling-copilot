<template>
  <v-container max-width="1100" class="py-8">
    <router-link to="/agents" class="overview-link"><v-icon size="16">mdi-arrow-left</v-icon> Agenten</router-link>
    <div class="d-flex align-center flex-wrap ga-3 mt-2 mb-2">
      <h1 class="text-h4">Werkzeuge</h1>
      <v-spacer />
      <v-btn color="primary" @click="openServer()">MCP-Server verbinden</v-btn>
      <v-btn :loading="loading" @click="load">Aktualisieren</v-btn>
    </div>
    <p class="text-body-2 mb-5">Alle Agenten, Subagenten und Abläufe können diese Werkzeuge nutzen. Eigene Werkzeuge kommen aus dem Code oder von einem MCP-Server.</p>
    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>
    <v-progress-linear v-if="loading" indeterminate />

    <v-card variant="outlined" class="mb-3 pa-4">
      <strong>Eingebaut</strong>
      <ToolList :tools="builtIn" />
    </v-card>
    <v-card v-for="server in servers" :key="server.id" variant="outlined" class="mb-3 pa-4">
      <div class="d-flex align-center flex-wrap ga-3">
        <v-icon icon="mdi-connection" color="primary-dark" />
        <strong>{{ server.title }}</strong>
        <v-chip size="small" :color="server.enabled ? 'success' : undefined">{{ server.enabled ? 'Aktiv' : 'Ausgeschaltet' }}</v-chip>
        <v-spacer />
        <v-btn :loading="saving === server.id" @click="save(server, { enabled: server.enabled })">{{ server.enabled ? 'Werkzeuge neu laden' : 'Status prüfen' }}</v-btn>
        <v-btn :disabled="!!saving" @click="openServer(server)">Bearbeiten</v-btn>
        <v-btn :disabled="!!saving" @click="save(server, { enabled: !server.enabled })">{{ server.enabled ? 'Ausschalten' : 'Einschalten' }}</v-btn>
      </div>
      <p v-if="server.description" class="text-body-2 mt-2">{{ server.description }}</p>
      <p class="text-caption text-medium-emphasis mt-1">{{ server.url }} · Werkzeuge geladen: {{ new Date(server.refreshed_at).toLocaleString('de-DE') }}</p>
      <ToolList :tools="server.tools" />
    </v-card>

    <v-dialog v-model="dialog" max-width="640" :persistent="!!saving" scrollable>
      <v-card :title="editing ? `„${editing.title}“ bearbeiten` : 'MCP-Server verbinden'">
        <v-form @submit.prevent="submit">
          <v-card-text class="server-form">
            <v-alert v-if="dialogError" type="error" variant="tonal">{{ dialogError }}</v-alert>
            <v-text-field v-model="form.title" label="Titel" variant="outlined" maxlength="120" autofocus hide-details />
            <v-text-field v-if="!editing" v-model="form.id" label="Kürzel" :placeholder="suggestedId" persistent-placeholder hint="Steht vor jedem Werkzeugnamen und bleibt fest: 2 bis 20 Kleinbuchstaben und Ziffern" persistent-hint variant="outlined" maxlength="20" />
            <v-text-field v-model="form.url" label="Adresse" placeholder="https://example.org/mcp" variant="outlined" maxlength="500" hint="Der Cluster muss sie erreichen" persistent-hint />
            <v-select v-model="form.transport" :items="TRANSPORTS" label="Übertragung" variant="outlined" hide-details />
            <v-text-field v-model="form.description" label="Beschreibung" variant="outlined" maxlength="1000" hide-details />
            <section>
              <h3 class="text-subtitle-2">Anmeldung</h3>
              <p class="text-caption text-medium-emphasis mb-2">Trage hier kein Passwort ein. Verweise auf ein Secret der Laufzeit, zum Beispiel <code>{{ HEADER_EXAMPLE }}</code>. Das Secret muss mit MCP_ beginnen.</p>
              <div v-for="(header, index) in form.headers" :key="index" class="header-row">
                <v-text-field v-model="header.name" label="Header" variant="outlined" density="compact" maxlength="80" hide-details />
                <v-text-field v-model="header.value" label="Wert" :placeholder="HEADER_EXAMPLE" variant="outlined" density="compact" maxlength="300" hide-details />
                <v-btn icon="mdi-close" size="small" variant="text" aria-label="Header entfernen" @click="form.headers.splice(index, 1)" />
              </div>
              <v-btn variant="tonal" size="small" prepend-icon="mdi-plus" :disabled="form.headers.length >= 10" @click="form.headers.push({ name: 'Authorization', value: '' })">Header hinzufügen</v-btn>
            </section>
          </v-card-text>
          <v-card-actions>
            <v-btn :disabled="!!saving" @click="dialog = false">Abbrechen</v-btn>
            <v-spacer />
            <v-btn type="submit" color="primary" variant="flat" :loading="!!saving" :disabled="!complete">{{ editing && !editing.enabled ? 'Speichern' : 'Verbinden und speichern' }}</v-btn>
          </v-card-actions>
        </v-form>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { slug } from '@/agents/editor/agentDefinition'
import ToolList from '@/agents/editor/ToolList.vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import agentDefinitions, { type CatalogBlock, type McpServer, type McpServerDetail } from '@/services/agentDefinitions'
import { agentErrorMessage } from '@/services/agents'

const HEADER_EXAMPLE = 'Bearer ${MCP_TOKEN}'
const TRANSPORTS: { value: McpServer['transport']; title: string }[] = [
  { value: 'streamable_http', title: 'Streamable HTTP (Standard)' },
  { value: 'sse', title: 'SSE (ältere Server)' }
]

const tools = ref<CatalogBlock[]>([])
const servers = ref<McpServerDetail[]>([])
const builtIn = computed(() => tools.value.filter((tool) => !tool.source))
const loading = ref(false)
const error = ref('')
const saving = ref<string | null>(null)

const load = async () => {
  loading.value = true
  error.value = ''
  try {
    const [catalog, connected] = await Promise.all([agentDefinitions.catalog(), agentDefinitions.servers()])
    tools.value = catalog.data.tools
    servers.value = connected.data
  } catch (cause) {
    error.value = agentErrorMessage(cause)
  } finally {
    loading.value = false
  }
}
onMounted(load)

const configOf = ({ id, title, description, url, transport, headers, enabled }: McpServer): McpServer => ({ id, title, description, url, transport, headers, enabled })
const replace = (next: McpServerDetail) => (servers.value = servers.value.map((entry) => (entry.id === next.id ? next : entry)))
const save = async (server: McpServerDetail, change: Partial<McpServer>) => {
  saving.value = server.id
  try {
    const { data } = await agentDefinitions.saveServer({ ...configOf(server), ...change }, server.revision)
    replace(data)
    notifySuccess(data.enabled ? `${data.tools.length} Werkzeuge geladen.` : 'Der Server ist ausgeschaltet.')
  } catch (cause) {
    notifyError(agentErrorMessage(cause))
  } finally {
    saving.value = null
  }
}

/* Dialog */

const dialog = ref(false)
const dialogError = ref('')
const editing = ref<McpServerDetail | null>(null)
const emptyForm = () => ({ id: '', title: '', description: '', url: '', transport: 'streamable_http' as McpServer['transport'], headers: [] as { name: string; value: string }[] })
const form = ref(emptyForm())
const suggestedId = computed(() => slug(form.value.title, 20).replace(/-/g, ''))
const id = computed(() => editing.value?.id ?? (form.value.id || suggestedId.value))
const complete = computed(() => !!form.value.title.trim() && /^https?:\/\/.+/.test(form.value.url.trim()) && /^[a-z][a-z0-9]{1,19}$/.test(id.value) && form.value.headers.every((header) => header.name && header.value))

const openServer = (server: McpServerDetail | null = null) => {
  editing.value = server
  form.value = server ? { ...emptyForm(), ...configOf(server), headers: Object.entries(server.headers).map(([name, value]) => ({ name, value })) } : emptyForm()
  dialogError.value = ''
  dialog.value = true
}
const submit = async () => {
  if (saving.value || !complete.value) return
  saving.value = id.value
  dialogError.value = ''
  const server: McpServer = { ...form.value, id: id.value, headers: Object.fromEntries(form.value.headers.map(({ name, value }) => [name, value])), enabled: editing.value?.enabled ?? true }
  try {
    if (editing.value) replace((await agentDefinitions.saveServer(server, editing.value.revision)).data)
    else servers.value.push((await agentDefinitions.connectServer(server)).data)
    dialog.value = false
  } catch (cause) {
    dialogError.value = agentErrorMessage(cause)
  } finally {
    saving.value = null
  }
}
</script>

<style scoped>
.overview-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: rgb(var(--v-theme-on-surface), 0.65);
  text-decoration: none;
  font-size: 0.78rem;
}

.server-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.header-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) auto;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}
</style>
