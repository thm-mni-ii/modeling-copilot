<template>
  <v-container class="py-5" :fluid="testing">
    <header class="editor-header">
      <div class="header-title">
        <router-link to="/agents" class="overview-link"><v-icon size="16">mdi-arrow-left</v-icon> Agenten</router-link>
        <h1 class="text-overline mt-2">{{ draft ? kindOf(draft.kind).title : 'Agent' }}</h1>
        <v-text-field v-if="draft" v-model="draft.title" class="agent-name" aria-label="Titel des Agenten" placeholder="Titel des Agenten" variant="plain" density="compact" hide-details maxlength="120" :disabled="busy" />
      </div>
      <div v-if="detail && draft" class="header-actions">
        <v-chip size="small" :color="detail.active_version && !detail.archived ? 'success' : undefined" variant="tonal">{{ detail.archived ? 'Archiviert' : detail.active_version ? `Aktiv: Version ${detail.active_version}` : 'Nicht veröffentlicht' }}</v-chip>
        <span class="save-state" role="status">{{ saveState }}</span>
        <v-btn variant="text" prepend-icon="mdi-history" :disabled="busy || !detail.versions.length" @click="historyDialog = true">Versionen</v-btn>
        <v-btn variant="tonal" prepend-icon="mdi-play-outline" :disabled="busy || !!issues.length" @click="startTest">{{ dirty ? 'Speichern & testen' : 'Testen' }}</v-btn>
        <v-btn variant="tonal" :loading="saving" :disabled="publishing || !dirty" @click="save">Entwurf speichern</v-btn>
        <v-btn color="primary" variant="flat" :disabled="busy || detail.archived || !!issues.length || (!dirty && !detail.unpublished_changes)" @click="publishDialog = true">Veröffentlichen</v-btn>
      </div>
    </header>
    <v-progress-linear v-if="loading" indeterminate class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">
      {{ error }}
      <v-btn v-if="conflict || !draft" variant="text" size="small" @click="load">{{ conflict ? 'Neuen Stand laden und eigene Änderungen verwerfen' : 'Erneut laden' }}</v-btn>
    </v-alert>

    <div v-if="draft && catalog && detail" class="editor-layout" :class="{ 'editor-layout--test': testing }">
      <div class="editor-main">
        <section class="editor-card graph-card mb-5" aria-label="Aufbau">
          <AgentGraph :items="graph.items" :links="graph.links" :selected="selectionKey(selection)" :active="activeKeys" :invalid="[...issuesByKey.keys()]" @select="selectKey" />
        </section>
        <div class="editor-grid" :class="{ 'editor-grid--detail': showDetail }">
          <aside class="editor-card" aria-label="Bestandteile">
            <button type="button" class="outline-row" :class="{ 'outline-row--active': selection.section === 'general' }" :aria-pressed="selection.section === 'general'" @click="select({ section: 'general' })">
              <v-icon size="18">mdi-tune</v-icon><span class="outline-copy"><strong>Grundlagen</strong></span>
              <v-icon v-if="issuesByKey.has('general')" color="error" size="18" aria-label="Angaben fehlen">mdi-alert-circle-outline</v-icon>
            </button>
            <section v-for="group in groups" :key="group.section" :aria-label="group.title">
              <div class="outline-header">
                <h2 class="text-subtitle-2">{{ group.title }}</h2>
                <v-menu v-if="group.section === 'node'">
                  <template #activator="{ props: menu }"><v-btn v-bind="menu" icon="mdi-plus" size="x-small" variant="tonal" aria-label="Schritt hinzufügen" :disabled="busy || draft.flow.nodes.length >= 30" /></template>
                  <v-list density="compact">
                    <v-list-item v-for="(info, type) in NODE_TYPES" :key="type" :title="info.title" :subtitle="info.hint" :prepend-icon="info.icon" @click="addNode(type)" />
                  </v-list>
                </v-menu>
                <v-btn v-else icon="mdi-plus" size="x-small" variant="tonal" :aria-label="`${group.singular} hinzufügen`" :disabled="busy || group.entries.length >= group.max" @click="add(group.section)" />
              </div>
              <p v-if="!group.entries.length" class="outline-empty">{{ group.empty }}</p>
              <button
                v-for="(entry, index) in group.entries"
                :key="index"
                type="button"
                class="outline-row"
                :class="{ 'outline-row--active': selectionKey(selection) === `${group.section}:${index}` }"
                :aria-pressed="selectionKey(selection) === `${group.section}:${index}`"
                @click="select({ section: group.section, index })"
              >
                <v-icon size="18">{{ entry.icon }}</v-icon>
                <span class="outline-copy"><strong>{{ entry.title }}</strong><span v-if="entry.subtitle">{{ entry.subtitle }}</span></span>
                <v-icon v-if="issuesByKey.has(`${group.section}:${index}`)" color="error" size="18" aria-label="Angaben fehlen">mdi-alert-circle-outline</v-icon>
              </button>
            </section>
          </aside>

          <v-form class="editor-card detail" :disabled="busy" @submit.prevent>
            <v-btn class="mobile-back" variant="text" prepend-icon="mdi-arrow-left" @click="showDetail = false">Zurück zur Übersicht</v-btn>
            <div class="detail-heading">
              <h2 ref="detailHeading" tabindex="-1" class="text-h5">{{ detailTitle }}</h2>
              <v-btn v-if="selection.section !== 'general'" icon="mdi-delete-outline" variant="text" :aria-label="`${detailTitle} entfernen`" :disabled="busy" @click="remove" />
            </div>
            <v-alert v-if="selectedIssues.length" type="warning" variant="tonal" density="compact">
              <ul class="pl-4">
                <li v-for="text in selectedIssues" :key="text">{{ text }}</li>
              </ul>
            </v-alert>
            <AgentGeneralFields v-if="selection.section === 'general'" v-model="draft" :catalog="catalog" :disabled="busy" />
            <AgentNodeFields v-else-if="selection.section === 'node'" :key="`node-${selection.index}`" v-model="draft.flow.nodes[selection.index]" :definition="draft" :catalog="catalog" />
            <StateFieldFields v-else-if="selection.section === 'state'" :key="`state-${selection.index}`" v-model="draft.flow.state[selection.index]" :taken="draft.flow.state.map((entry) => entry.name)" @rename="renameField(selection.index, $event)" />
            <template v-else-if="selection.section === 'subagent'">
              <AgentNameField :key="`subagent-${selection.index}`" :name="draft.subagents[selection.index].name" :taken="draft.subagents.map((entry) => entry.name)" @rename="rename('subagents', selection.index, $event)" />
              <v-textarea v-model="draft.subagents[selection.index].description" label="Zuständigkeit" hint="Danach entscheidet der Agent, welche Teilaufgaben er hierher gibt" persistent-hint variant="outlined" rows="2" auto-grow maxlength="1000" />
              <AgentLoopFields v-model="draft.subagents[selection.index]" :catalog="catalog" inherit-model instructions-hint="Der Subagent sieht nur diese Anweisung und seine Teilaufgabe, nicht das Gespräch">
                <v-select v-if="draft.skills.length" v-model="draft.subagents[selection.index].skills" :items="draft.skills.map((entry) => entry.name)" label="Skills" multiple chips variant="outlined" hide-details />
              </AgentLoopFields>
            </template>
            <template v-else>
              <AgentNameField :key="`skill-${selection.index}`" :name="draft.skills[selection.index].name" :taken="draft.skills.map((entry) => entry.name)" @rename="rename('skills', selection.index, $event)" />
              <v-textarea v-model="draft.skills[selection.index].description" label="Wofür und wann?" hint="Der Agent sieht zuerst nur diesen Text und lädt den Inhalt bei Bedarf" persistent-hint variant="outlined" rows="2" auto-grow maxlength="1000" />
              <v-textarea v-model="draft.skills[selection.index].content" label="Inhalt (Markdown)" variant="outlined" rows="12" auto-grow max-rows="30" maxlength="20000" counter />
            </template>
          </v-form>
        </div>
      </div>
      <AgentTestPanel v-if="testing" ref="testPanel" class="test-column" :outdated="testedRevision !== detail.revision || dirty" :tool-titles="toolTitles" :step-titles="stepTitles" @restart="startTest" @close="closeTest" @steps="activeSteps = $event" />
    </div>

    <v-dialog v-model="publishDialog" max-width="520" :persistent="publishing">
      <v-card title="Agent veröffentlichen?">
        <v-card-text>
          <p>Der aktuelle Entwurf wird als neue Version gespeichert. Neue Sitzungen starten damit. Laufende Sitzungen behalten ihre Version.</p>
          <v-alert v-if="error" type="error" variant="tonal" class="mt-3">{{ error }}</v-alert>
        </v-card-text>
        <v-card-actions><v-btn :disabled="busy" @click="publishDialog = false">Abbrechen</v-btn><v-spacer /><v-btn color="primary" variant="flat" :loading="busy" @click="publish">Veröffentlichen</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
    <v-dialog v-model="historyDialog" max-width="720" scrollable>
      <v-card title="Versionen">
        <v-card-text>
          <p class="text-body-2 mb-3">Neue Sitzungen starten mit der aktiven Version. Eine andere Version zu aktivieren, ändert den Entwurf nicht.</p>
          <v-card v-for="version in detail?.versions" :key="version.version" variant="outlined" class="pa-4 mb-3">
            <div class="d-flex flex-wrap align-center ga-2">
              <strong>Version {{ version.version }}</strong>
              <v-chip v-if="version.version === detail?.active_version" size="small" color="success">Aktiv</v-chip>
              <v-spacer />
              <v-btn size="small" variant="text" :disabled="busy" @click="loadVersion(version.version)">In den Entwurf übernehmen</v-btn>
              <v-btn size="small" variant="tonal" :disabled="busy || version.version === detail?.active_version" @click="activate(version.version)">Aktivieren</v-btn>
            </div>
            <p class="text-caption text-medium-emphasis">{{ new Date(version.published_at).toLocaleString('de-DE') }} · {{ version.published_by }}</p>
          </v-card>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="historyDialog = false">Schließen</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
    <v-dialog :model-value="!!leaveResolver" max-width="520" @update:model-value="!$event && resolveLeave(false)">
      <v-card title="Editor verlassen?">
        <v-card-text>Ungespeicherte Änderungen gehen beim Verlassen verloren.</v-card-text>
        <v-card-actions><v-btn @click="resolveLeave(false)">Im Editor bleiben</v-btn><v-spacer /><v-btn color="error" @click="resolveLeave(true)">Editor verlassen</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { definitionGraph, issueKey, issueText, kindOf, newNode, newSkill, newStateField, newSubagent, NODE_TYPES, nodeTitle, removeNode, renameStateField, replaceReference, selectionKey, type Selection } from '@/agents/editor/agentDefinition'
import AgentGeneralFields from '@/agents/editor/AgentGeneralFields.vue'
import AgentGraph from '@/agents/editor/AgentGraph.vue'
import AgentLoopFields from '@/agents/editor/AgentLoopFields.vue'
import AgentNameField from '@/agents/editor/AgentNameField.vue'
import AgentNodeFields from '@/agents/editor/AgentNodeFields.vue'
import AgentTestPanel from '@/agents/editor/AgentTestPanel.vue'
import StateFieldFields from '@/agents/editor/StateFieldFields.vue'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import agentDefinitions, { type AgentCatalog, type AgentDefinition, type AgentDefinitionDetail, type DefinitionIssue, type FlowNode } from '@/services/agentDefinitions'
import { agentErrorMessage } from '@/services/agents'

const CHECK_DELAY_MS = 600

const route = useRoute()
const catalog = shallowRef<AgentCatalog | null>(null)
const detail = ref<AgentDefinitionDetail | null>(null)
const draft = ref<AgentDefinition | null>(null)
const baseline = ref('')
const loading = ref(false)
const saving = ref(false)
const publishing = ref(false)
const busy = computed(() => saving.value || publishing.value)
const error = ref('')
const conflict = ref(false)
const publishDialog = ref(false)
const historyDialog = ref(false)

const snapshot = computed(() => JSON.stringify(draft.value))
const dirty = computed(() => !!draft.value && snapshot.value !== baseline.value)
const saveState = computed(() => {
  if (issues.value.length) return `${issues.value.length} offene ${issues.value.length === 1 ? 'Angabe' : 'Angaben'}${dirty.value ? ', ungespeichert' : ''}`
  if (dirty.value) return 'Ungespeicherte Änderungen'
  return detail.value?.unpublished_changes ? 'Entwurf gespeichert, noch nicht veröffentlicht' : 'Veröffentlicht'
})

/* Loading and saving */

const fail = (cause: unknown) => {
  const { status, data } = (cause as { response?: { status?: number; data?: { code?: string } } }).response ?? {}
  conflict.value = status === 409 && data?.code === 'CONFLICT'
  error.value = conflict.value ? 'Der Agent wurde inzwischen an anderer Stelle geändert.' : agentErrorMessage(cause)
}
/** Takes over the server state; the draft only when it is the saved one. */
const accept = (next: AgentDefinitionDetail, withDraft = true) => {
  detail.value = next
  if (!withDraft) return
  draft.value = structuredClone(next.draft)
  baseline.value = JSON.stringify(next.draft)
  issues.value = next.issues
}
let generation = 0
const load = async () => {
  const current = ++generation
  loading.value = true
  error.value = ''
  conflict.value = false
  try {
    const [loadedCatalog, loaded] = await Promise.all([agentDefinitions.catalog(), agentDefinitions.get(String(route.params.id))])
    if (current !== generation) return
    catalog.value = loadedCatalog.data
    accept(loaded.data)
    selection.value = { section: 'general' }
  } catch (cause) {
    if (current === generation) fail(cause)
  } finally {
    if (current === generation) loading.value = false
  }
}
const save = async () => {
  if (!draft.value || !detail.value || busy.value) return false
  if (!dirty.value) return true
  saving.value = true
  error.value = ''
  try {
    accept((await agentDefinitions.save(draft.value, detail.value.revision)).data)
    return true
  } catch (cause) {
    fail(cause)
    return false
  } finally {
    saving.value = false
  }
}
const publish = async () => {
  if (!(await save()) || !detail.value) return
  publishing.value = true
  try {
    accept((await agentDefinitions.publish(detail.value.id, detail.value.revision)).data)
    publishDialog.value = false
    notifySuccess(`Version ${detail.value.active_version} ist veröffentlicht.`)
  } catch (cause) {
    fail(cause)
  } finally {
    publishing.value = false
  }
}
const activate = async (version: number) => {
  if (!detail.value) return
  publishing.value = true
  try {
    accept((await agentDefinitions.activate(detail.value.id, version, detail.value.revision)).data, false)
  } catch (cause) {
    notifyError(agentErrorMessage(cause))
  } finally {
    publishing.value = false
  }
}
const loadVersion = async (version: number) => {
  if (!detail.value) return
  try {
    const { data } = await agentDefinitions.version(detail.value.id, version)
    selection.value = { section: 'general' }
    draft.value = { ...data, version: 0 }
    historyDialog.value = false
  } catch (cause) {
    notifyError(agentErrorMessage(cause))
  }
}

/* Checks: the server knows what can run */

const issues = ref<DefinitionIssue[]>([])
let checkTimer: ReturnType<typeof setTimeout> | undefined
watch(snapshot, (checked) => {
  clearTimeout(checkTimer)
  if (!draft.value || checked === baseline.value) return
  checkTimer = setTimeout(async () => {
    try {
      const { data } = await agentDefinitions.check(draft.value!)
      if (checked === snapshot.value) issues.value = data
    } catch {
      // Saving and publishing check again and report the error.
    }
  }, CHECK_DELAY_MS)
})
const issuesByKey = computed(() => {
  const grouped = new Map<string, string[]>()
  for (const issue of draft.value ? issues.value : []) {
    const key = issueKey(issue, draft.value!)
    grouped.set(key, [...(grouped.get(key) ?? []), issueText(issue)])
  }
  return grouped
})

/* Selection and structure */

const selection = ref<Selection>({ section: 'general' })
const showDetail = ref(false)
const detailHeading = ref<HTMLElement | null>(null)
const selectedIssues = computed(() => issuesByKey.value.get(selectionKey(selection.value)) ?? [])
const select = async (next: Selection) => {
  selection.value = next
  showDetail.value = true
  await nextTick()
  detailHeading.value?.focus({ preventScroll: true })
}
const selectKey = (key: string) => {
  const [section, index] = key.split(':')
  void select(section === 'general' ? { section } : ({ section, index: Number(index) } as Selection))
}

const groups = computed(() => {
  const current = draft.value!
  return [
    ...(current.kind === 'flow'
      ? [{ section: 'node' as const, title: 'Schritte', singular: 'Schritt', max: 30, empty: 'Füge den ersten Schritt hinzu.', entries: current.flow.nodes.map((node) => ({ icon: NODE_TYPES[node.type].icon, title: nodeTitle(node), subtitle: node.title ? NODE_TYPES[node.type].title : '' })) },
         { section: 'state' as const, title: 'Zustand', singular: 'Zustandsfeld', max: 30, empty: 'Werte, die Schritte untereinander weitergeben.', entries: current.flow.state.map((field) => ({ icon: 'mdi-database-outline', title: field.name, subtitle: field.description })) }]
      : []),
    { section: 'subagent' as const, title: 'Subagenten', singular: 'Subagent', max: 10, empty: 'Übernehmen abgegrenzte Teilaufgaben.', entries: current.subagents.map((entry) => ({ icon: 'mdi-robot-outline', title: entry.name, subtitle: entry.description })) },
    { section: 'skill' as const, title: 'Skills', singular: 'Skill', max: 20, empty: 'Anleitungen, die der Agent bei Bedarf lädt.', entries: current.skills.map((entry) => ({ icon: 'mdi-book-open-variant', title: entry.name, subtitle: entry.description })) }
  ]
})
const detailTitle = computed(() => {
  const { section } = selection.value
  return section === 'general' ? 'Grundlagen' : (groups.value.find((group) => group.section === section)?.entries[(selection.value as { index: number }).index]?.title ?? '')
})

const addNode = (type: FlowNode['type']) => {
  const { flow } = draft.value!
  const node = newNode(type, draft.value!)
  flow.nodes.push(node)
  flow.entry ??= node.id
  void select({ section: 'node', index: flow.nodes.length - 1 })
}
const add = (section: 'state' | 'subagent' | 'skill') => {
  const current = draft.value!
  const count = section === 'state' ? current.flow.state.push(newStateField(current)) : section === 'subagent' ? current.subagents.push(newSubagent(current)) : current.skills.push(newSkill(current))
  void select({ section, index: count - 1 })
}
const remove = () => {
  const current = draft.value!
  const target = selection.value
  if (target.section === 'general') return
  // Leave the entry before it disappears from the list.
  selection.value = { section: 'general' }
  if (target.section === 'node') removeNode(current, target.index)
  else if (target.section === 'state') current.flow.state.splice(target.index, 1)
  else {
    const list = target.section === 'subagent' ? 'subagents' : 'skills'
    replaceReference(current, list, current[list][target.index].name, null)
    current[list].splice(target.index, 1)
  }
}
const rename = (list: 'subagents' | 'skills', index: number, name: string) => {
  const entry = draft.value![list][index]
  replaceReference(draft.value!, list, entry.name, name)
  entry.name = name
}
const renameField = (index: number, name: string) => {
  const field = draft.value!.flow.state[index]
  renameStateField(draft.value!, field.name, name)
  field.name = name
}
// Steps and state exist only in a flow.
watch(() => draft.value?.kind, (kind) => {
  if (kind !== 'flow' && ['node', 'state'].includes(selection.value.section)) selection.value = { section: 'general' }
})

const toolTitles = computed(() => Object.fromEntries((catalog.value?.tools ?? []).map((tool) => [tool.name, tool.title])))
const stepTitles = computed(() => Object.fromEntries((draft.value?.flow.nodes ?? []).map((node) => [node.id, nodeTitle(node)])))
const graph = computed(() => definitionGraph(draft.value!, (name) => toolTitles.value[name] ?? name))

/* Test */

const testing = ref(false)
const testPanel = ref<InstanceType<typeof AgentTestPanel> | null>(null)
const testedRevision = ref(0)
const activeSteps = ref<string[]>([])
const activeKeys = computed(() => {
  if (!activeSteps.value.length || !draft.value) return []
  if (draft.value.kind !== 'flow') return ['general']
  return draft.value.flow.nodes.flatMap((node, index) => (activeSteps.value.includes(node.id) ? [`node:${index}`] : []))
})
const startTest = async () => {
  if (!(await save()) || !detail.value) return
  testing.value = true
  testedRevision.value = detail.value.revision
  await nextTick()
  await testPanel.value?.start(detail.value.id)
}
const closeTest = () => {
  testing.value = false
  activeSteps.value = []
}

/* Leaving */

const leaveResolver = shallowRef<((leave: boolean) => void) | null>(null)
const resolveLeave = (leave: boolean) => {
  const resolve = leaveResolver.value
  leaveResolver.value = null
  resolve?.(leave)
}
const canLeave = () => {
  if (busy.value || leaveResolver.value) return false
  return !dirty.value || new Promise<boolean>((resolve) => (leaveResolver.value = resolve))
}
const beforeUnload = (event: BeforeUnloadEvent) => {
  if (dirty.value) event.preventDefault()
}
onBeforeRouteLeave(canLeave)
onBeforeRouteUpdate((to) => to.params.id === route.params.id || canLeave())
watch(
  () => route.params.id,
  (id) => {
    if (!id) return
    closeTest()
    draft.value = null
    void load()
  },
  { immediate: true }
)
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onBeforeUnmount(() => {
  generation++
  clearTimeout(checkTimer)
  window.removeEventListener('beforeunload', beforeUnload)
  resolveLeave(false)
})
</script>

<style scoped>
.editor-header {
  position: sticky;
  top: var(--v-layout-top, 64px);
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 0 20px;
  margin-bottom: 16px;
  background: rgb(var(--v-theme-background));
  border-bottom: 1px solid rgb(var(--v-theme-on-surface), 0.1);
}

.header-title {
  min-width: 180px;
  flex: 1;
}

.overview-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: rgb(var(--v-theme-on-surface), 0.65);
  text-decoration: none;
  font-size: 0.78rem;
}

.header-title h1 {
  line-height: 1.4;
}

.agent-name {
  max-width: 540px;
}

.agent-name :deep(input) {
  font-size: 1.4rem;
  font-weight: 650;
  padding-top: 0;
}

.header-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}

.save-state {
  font-size: 0.72rem;
  opacity: 0.7;
}

.editor-card {
  min-width: 0;
  overflow: hidden;
  border: 1px solid rgb(var(--v-theme-on-surface), 0.13);
  border-radius: 16px;
  background: rgb(var(--v-theme-surface));
}

.editor-grid {
  display: grid;
  grid-template-columns: minmax(240px, 300px) minmax(0, 1fr);
  align-items: start;
  gap: 24px;
}

.editor-main {
  min-width: 0;
}

.editor-layout--test {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(340px, 420px);
  align-items: start;
  gap: 24px;
}

.outline-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 12px 8px 16px;
  border-top: 1px solid rgb(var(--v-theme-on-surface), 0.08);
}

.outline-empty {
  padding: 0 16px 12px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-on-surface), 0.65);
}

.outline-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px 10px 13px;
  border-left: 3px solid transparent;
  text-align: left;
}

.outline-row--active {
  background: rgb(var(--v-theme-primary), 0.08);
  border-left-color: rgb(var(--v-theme-primary));
}

.outline-row:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: -2px;
}

.outline-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.outline-copy strong {
  font-size: 0.82rem;
  overflow-wrap: anywhere;
}

.outline-copy > span {
  overflow: hidden;
  font-size: 0.69rem;
  opacity: 0.7;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 24px 28px 32px;
}

.detail-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.detail-heading h2:focus {
  outline: none;
}

.test-column {
  position: sticky;
  top: calc(var(--v-layout-top, 64px) + 140px);
  height: calc(100vh - var(--v-layout-top, 64px) - 160px);
  min-height: 420px;
}

.mobile-back {
  display: none;
}

@media (max-width: 1200px) {
  .editor-header {
    position: static;
    flex-wrap: wrap;
  }

  .header-actions {
    justify-content: flex-start;
  }

  .editor-layout--test {
    grid-template-columns: minmax(0, 1fr);
  }

  .test-column {
    position: static;
    height: 560px;
  }
}

@media (max-width: 760px) {
  .editor-grid {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }

  .detail,
  .editor-grid--detail aside {
    display: none;
  }

  .editor-grid--detail .detail {
    display: flex;
    padding: 16px;
  }

  .mobile-back {
    display: inline-flex;
    align-self: flex-start;
  }
}
</style>
