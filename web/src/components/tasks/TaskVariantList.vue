<template>
  <div>
    <div class="d-flex align-center flex-wrap ga-2 mb-2">
      <p class="variant-list__intro text-body-2 mb-0">Variants are different ways to work on the same task: with given parts, with steps, or with another text. The complete task always stays available next to them. Learners reach a variant through a learning path.</p>
      <v-spacer />
      <v-menu v-if="!readonly" location="bottom end">
        <template #activator="{ props: menuProps }">
          <v-btn v-bind="menuProps" data-tour="variant-new" color="primary" variant="tonal" prepend-icon="mdi-plus" append-icon="mdi-chevron-down" :disabled="!hasLanguage || busy">New variant</v-btn>
        </template>
        <v-list data-tour="variant-templates" max-width="440" lines="three">
          <v-list-item v-for="row in VARIANT_TEMPLATES" :key="row.value" :prepend-icon="row.icon" :title="row.title" :subtitle="row.description" :disabled="row.value !== 'create' && !solutionXml" @click="emit('add', row.value)" />
          <v-list-item v-if="!solutionXml" subtitle="The other kinds start from the sample solution." title="Add a sample solution" prepend-icon="mdi-arrow-right" @click="emit('open-solution')" />
        </v-list>
      </v-menu>
    </div>
    <p v-if="!hasLanguage && !readonly" class="text-caption text-medium-emphasis">Select a modeling language under Task first.</p>

    <v-table density="comfortable" class="variant-list">
      <thead>
        <tr><th scope="col">Name</th><th scope="col">Kind</th><th scope="col">Learners start with</th><th scope="col">What to do</th><th scope="col">Steps</th><th scope="col">Release</th><th scope="col"><span class="d-sr-only">Actions</span></th></tr>
      </thead>
      <tbody>
        <tr>
          <td><strong>Complete task</strong><div class="text-caption text-medium-emphasis">Complete text and sample solution</div></td>
          <td>Create</td>
          <td>Empty canvas</td>
          <td><span v-if="solutionCount" class="variant-list__added">+{{ solutionCount }}</span><template v-else>–</template></td>
          <td>None</td>
          <td><span v-if="solutionCount">Ready</span><span v-else class="text-medium-emphasis">No sample solution</span></td>
          <td />
        </tr>
        <tr v-for="row in rows" :key="row.variant.id">
          <td>
            <button type="button" class="variant-list__name" :disabled="busy || readonly" @click="emit('open', row.variant.id)">{{ row.variant.name || 'Without a name' }}</button>
            <div v-if="row.variant.learningGoal" class="text-caption text-medium-emphasis variant-list__goal">{{ row.variant.learningGoal }}</div>
            <div v-if="row.variant.contentHtml !== null" class="text-caption text-medium-emphasis">Own text</div>
          </td>
          <td>{{ row.kind }}</td>
          <td>{{ row.variant.startModel ? `${row.given} given${row.variant.startModel.protected ? ', protected' : ''}` : 'Empty canvas' }}</td>
          <td>
            <span v-if="row.changes" class="variant-list__changes">
              <span v-if="row.changes.added.length" class="variant-list__added" title="to add">+{{ row.changes.added.length }}</span>
              <span v-if="row.changes.changed.length" class="variant-list__changed" title="to change">~{{ row.changes.changed.length }}</span>
              <span v-if="row.changes.removed.length" class="variant-list__removed" title="to remove">−{{ row.changes.removed.length }}</span>
              <template v-if="!row.total">Nothing</template>
            </span>
            <template v-else>–</template>
            <div v-if="row.gap" class="text-caption text-medium-emphasis">Ends {{ row.gap }} {{ row.gap === 1 ? 'part' : 'parts' }} away from the complete solution</div>
          </td>
          <td>{{ row.variant.steps.length || 'None' }}<div v-if="row.hidden" class="text-caption text-medium-emphasis">Mistakes are not named</div></td>
          <td><span v-if="!row.blockers.length">Ready</span><span v-else class="text-error variant-list__blocker">{{ row.blockers[0] }}<template v-if="row.blockers.length > 1"> (+{{ row.blockers.length - 1 }})</template></span></td>
          <td class="text-no-wrap text-right">
            <template v-if="!readonly">
              <v-btn data-tour="variant-edit" size="small" variant="text" prepend-icon="mdi-pencil-outline" :disabled="busy" @click="emit('open', row.variant.id)">Edit</v-btn>
              <v-menu location="bottom end">
                <template #activator="{ props: menuProps }"><v-btn v-bind="menuProps" size="small" icon="mdi-dots-vertical" variant="text" :disabled="busy" :aria-label="`More actions for ${row.variant.name}`" /></template>
                <v-list density="compact">
                  <v-list-item title="Duplicate" prepend-icon="mdi-content-copy" @click="emit('duplicate', row.variant.id)" />
                  <v-list-item title="Delete" prepend-icon="mdi-delete-outline" @click="removing = row.variant" />
                </v-list>
              </v-menu>
            </template>
          </td>
        </tr>
      </tbody>
    </v-table>

    <v-dialog :model-value="Boolean(removing)" max-width="460" @update:model-value="!$event && (removing = null)">
      <v-card title="Delete variant?">
        <v-card-text>“{{ removing?.name }}” is removed from the draft. Learning paths keep the release they already use.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="removing = null">Cancel</v-btn><v-btn color="error" @click="remove">Delete variant</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { TaskVariant } from '@/services/api/types/guide'
import { changeCount, contents, solutionGap, VARIANT_TEMPLATES, variantKind, variantWork, type VariantTemplate } from '@/utils/taskVariants'

const props = defineProps<{ variants: TaskVariant[]; solutionXml: string | null; blockersOf: (variant: TaskVariant) => string[]; hasLanguage: boolean; readonly: boolean; busy: boolean }>()
const emit = defineEmits<{ add: [template: VariantTemplate]; open: [id: string]; duplicate: [id: string]; remove: [id: string]; 'open-solution': [] }>()

const solutionCount = computed(() => (props.solutionXml ? contents(props.solutionXml).size : 0))
const rows = computed(() => props.variants.map((variant) => {
  const work = variantWork(variant, props.solutionXml)
  const gap = solutionGap(variant, props.solutionXml)
  return {
    variant,
    kind: variantKind(variant, props.solutionXml),
    given: work.given,
    changes: work.changes,
    total: work.changes ? changeCount(work.changes) : 0,
    gap: gap ? changeCount(gap) : 0,
    hidden: variant.steps.some((step) => step.feedback === 'hidden'),
    blockers: props.blockersOf(variant)
  }
}))
const removing = ref<TaskVariant | null>(null)
const remove = () => {
  if (removing.value) emit('remove', removing.value.id)
  removing.value = null
}
</script>

<style scoped>
.variant-list__intro { flex: 1 1 320px; max-width: 80ch; }
.variant-list :deep(td) { vertical-align: top; padding-block: 8px !important; }
.variant-list__name { font-weight: 600; text-align: left; overflow-wrap: anywhere; }
.variant-list__name:not(:disabled):hover { text-decoration: underline; }
.variant-list__name:focus-visible { outline: 2px solid rgb(var(--v-theme-primary-dark)); outline-offset: 2px; }
.variant-list__goal { max-width: 48ch; }
.variant-list__blocker { display: inline-block; max-width: 36ch; }
.variant-list__changes { display: inline-flex; gap: 8px; }
.variant-list__added { color: rgb(var(--v-theme-success)); font-weight: 600; }
.variant-list__changed { color: #6a1b9a; font-weight: 600; }
.variant-list__removed { color: rgb(var(--v-theme-error)); font-weight: 600; }
</style>
