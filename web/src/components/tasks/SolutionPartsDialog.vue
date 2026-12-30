<template>
  <v-dialog :model-value="true" max-width="640" scrollable @update:model-value="emit('close')">
    <v-card>
      <v-card-title>{{ title }}</v-card-title>
      <v-card-text class="pt-0">
        <p class="text-body-2 text-medium-emphasis mb-2">Tick what the model contains after this step. New parts also belong to all later steps; parts you clear here stay in the later ones.</p>
        <v-checkbox :model-value="chosen.size === ids.length" :indeterminate="chosen.size > 0 && chosen.size < ids.length" label="Complete solution" density="compact" hide-details @update:model-value="chosen = new Set($event ? ids : [])" />
        <v-divider class="my-1" />
        <v-checkbox v-for="row in elementRows" :key="row.id" :model-value="chosen.has(row.id)" density="compact" hide-details :style="{ paddingInlineStart: `${row.depth * 24}px` }" @update:model-value="toggle(row.id, Boolean($event))">
          <template #label><span>{{ row.label }} <span class="text-caption text-medium-emphasis">{{ row.type }}</span></span></template>
        </v-checkbox>
        <template v-if="connectionRows.length">
          <h3 class="text-subtitle-2 mt-3">Connections</h3>
          <v-checkbox v-for="row in connectionRows" :key="row.id" :model-value="chosen.has(row.id)" :disabled="!row.possible" density="compact" hide-details @update:model-value="toggle(row.id, Boolean($event))">
            <template #label><span>{{ row.label }} <span class="text-caption text-medium-emphasis">{{ row.type }}</span></span></template>
          </v-checkbox>
        </template>
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn @click="emit('close')">Cancel</v-btn><v-btn color="primary" variant="flat" :disabled="!chosen.size" @click="emit('apply', [...chosen])">Apply</v-btn></v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { guideElements, type GuideElement } from '@/utils/taskGuide'

const props = defineProps<{ title: string; solutionXml: string; selected: string[]; typeNames: Map<string, string> }>()
const emit = defineEmits<{ apply: [ids: string[]]; close: [] }>()

const elements = guideElements(props.solutionXml)
const ids = [...elements.keys()]
const chosen = ref(new Set(props.selected.filter((id) => elements.has(id))))
const typeName = (element: GuideElement) => props.typeNames.get(element.type) ?? element.type
const nameOf = (id: string) => {
  const element = elements.get(id)
  return element ? element.label || typeName(element) : '…'
}
const childrenOf = (id: string) => ids.filter((key) => elements.get(key)!.owner === id && !elements.get(key)!.connection)

const elementRows = computed(() => {
  const rows: { id: string; label: string; type: string; depth: number }[] = []
  const visit = (owner: string, depth: number) => childrenOf(owner).forEach((id) => {
    rows.push({ id, label: nameOf(id), type: typeName(elements.get(id)!), depth })
    visit(id, depth + 1)
  })
  visit('', 0)
  return rows
})
const connectionRows = computed(() => ids.filter((id) => elements.get(id)!.connection).map((id) => {
  const element = elements.get(id)!
  return { id, label: `${nameOf(element.source)} → ${nameOf(element.target)}`, type: typeName(element), possible: chosen.value.has(element.source) && chosen.value.has(element.target) }
}))

const toggle = (id: string, on: boolean) => {
  const next = new Set(chosen.value)
  const withParts = (key: string) => {
    if (on) next.add(key)
    else next.delete(key)
    childrenOf(key).forEach(withParts)
  }
  withParts(id)
  // A part needs the element that contains it.
  for (let owner = elements.get(id)!.owner; on && owner; owner = elements.get(owner)?.owner ?? '') next.add(owner)
  // Connections follow their elements, but can be cleared on their own.
  for (const [key, element] of elements) {
    if (!element.connection || key === id) continue
    const attached = next.has(element.source) && next.has(element.target)
    if (!attached) next.delete(key)
    else if (on && !(chosen.value.has(element.source) && chosen.value.has(element.target))) next.add(key)
  }
  chosen.value = next
}
</script>
