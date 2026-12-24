<template>
  <section aria-label="Design check">
    <div class="d-flex flex-wrap align-center ga-2 mb-2">
      <h3 class="text-subtitle-1">Design check</h3>
      <v-spacer />
      <v-btn size="small" variant="tonal" :loading="running === 'structure'" :disabled="Boolean(running)" @click="check('structure')">Check structure</v-btn>
      <v-btn size="small" variant="tonal" color="primary" :loading="running === 'data'" :disabled="Boolean(running)" @click="check('data')">Check with data</v-btn>
    </div>
    <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-2">{{ error }}</v-alert>
    <p v-if="!shown" class="text-body-2">The structure check finds places where the tables may reach their limits. The check with data shows where this really happens.</p>
    <template v-else>
      <p class="text-caption text-medium-emphasis mb-2" role="status">{{ shown.stage === 'data' ? `Checked with ${shown.rowCount} rows` : 'Checked without data' }}, {{ new Date(shown.startedAt).toLocaleString() }}</p>
      <p v-if="!shown.findings.length" class="text-body-2">No weakness found. This does not mean that the design has none.</p>
      <v-list v-else density="compact" class="pa-0" aria-label="Findings">
        <v-list-item v-for="finding in shown.findings" :key="finding.id" :active="finding.id === selectedId" color="primary" class="px-2" @click="select(finding.id, { table: finding.table, columns: finding.columns, rows: finding.evidence?.rows ?? [], elementIds: finding.elementIds })">
          <div class="d-flex flex-wrap align-center ga-2">
            <v-chip size="x-small" variant="tonal" :color="STATUS[finding.status].color">{{ STATUS[finding.status].label }}</v-chip>
            <span class="text-caption text-medium-emphasis">{{ TESTS[finding.test] }}</span>
          </div>
          <p class="text-body-2">{{ finding.observation }}</p>
          <p v-if="finding.evidence" class="text-caption">{{ finding.evidence.message }}</p>
          <p v-for="row in rejectedOf(finding)" :key="row" class="text-caption text-error">Rejected: {{ rowText(shown.rejections[row]) }}</p>
          <p v-if="finding.basis" class="text-caption text-medium-emphasis mt-1">
            <strong>Violates:</strong> {{ finding.basis.violates }}<br>
            <strong>Why:</strong> {{ finding.basis.reason }}<br>
            <strong>Found by:</strong> {{ finding.basis.method }}
          </p>
        </v-list-item>
      </v-list>
      <template v-if="shown.normalForms.length">
        <h4 class="text-subtitle-2 mt-3">Normal forms</h4>
        <p class="text-caption text-medium-emphasis">
          {{ shown.stage === 'data' ? 'Computed from the keys and the dependencies in these rows. Such a dependency may be a coincidence, more rows can refute it.' : 'Without rows only the keys are known as dependencies. They violate nothing, so no normal form can be determined yet.' }}
        </p>
        <section v-for="form in shown.normalForms" :key="form.table" class="mt-2" :aria-label="`Normal form of ${form.table}`">
          <div class="d-flex flex-wrap align-center ga-2">
            <strong class="text-body-2">{{ form.table }}</strong>
            <v-chip size="x-small" variant="tonal" :color="form.violations.length ? 'warning' : undefined">{{ formText(form) }}</v-chip>
          </div>
          <p class="text-caption text-medium-emphasis">Candidate keys: {{ form.candidateKeys.map(key => `(${key.join(', ')})`).join(', ') }}</p>
          <p v-for="dependency in form.dependencies" :key="dependency.determinant.join()" class="text-caption text-medium-emphasis">{{ dependency.determinant.join(', ') }} → {{ dependency.dependents.join(', ') }} ({{ dependency.origin === 'schema' ? 'key' : 'seen in the rows' }})</p>
          <p v-if="shown.stage === 'data' && form.undecided" class="text-caption text-medium-emphasis">{{ form.undecided }} more possible dependencies are neither shown nor refuted by these rows.</p>
          <v-list v-if="form.violations.length" density="compact" class="pa-0" :aria-label="`Violations in ${form.table}`">
            <v-list-item
              v-for="violation in form.violations" :key="violation.id" :active="violation.id === selectedId" color="primary" class="px-2"
              @click="select(violation.id, { table: form.table, columns: [...violation.determinant, ...violation.dependents], rows: violation.rows, elementIds: violation.elementIds, violating: violation.dependents })"
            >
              <p class="text-body-2 mb-1">{{ caseText(violation) }}</p>
              <p class="text-caption">
                <strong>Violates:</strong> {{ violation.form }}<br>
                <strong>Why:</strong> {{ violation.reason }}<br>
                <strong>Found by:</strong> {{ violation.method }}
              </p>
            </v-list-item>
          </v-list>
        </section>
      </template>
      <template v-if="unexplained.length">
        <h4 class="text-subtitle-2 mt-3">Rejected without a finding</h4>
        <p class="text-caption text-medium-emphasis">Can these rows happen in reality? If not, the test data is wrong and not the model.</p>
        <ul class="text-caption pl-4"><li v-for="(row, index) in unexplained" :key="index"><strong>{{ row.table }}</strong>: {{ rowText(row) }}</li></ul>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { DesignCheck, DesignFinding, DesignRejection, NormalForm, NormalFormViolation } from '@/services/api/types/databaseGeneration'
import databaseGenerations from '@/services/databaseGenerations'

const TESTS: Record<DesignFinding['test'], string> = {
  store_two_things: 'Store two different things', split_field: 'Split the content of a field', add_value: 'Add one more value',
  change_fact: 'Change one fact', store_alone: 'Store a new thing on its own', delete_one: 'Delete one thing'
}
const STATUS: Record<DesignFinding['status'], { label: string; color?: string }> = {
  suspected: { label: 'Suspected', color: 'warning' }, confirmed: { label: 'Confirmed', color: 'error' }, not_observed: { label: 'Not seen in the data' }
}

/** Where a finding is, in the tables and in the diagram. */
export interface DesignPlace { table: string; columns: string[]; rows: Record<string, string | null>[]; elementIds: string[]; violating?: string[] }

const props = defineProps<{ generationId: string; shown: DesignCheck | null }>()
const emit = defineEmits<{ checked: []; select: [place: DesignPlace] }>()

const rejectedOf = (finding: DesignFinding) => finding.evidence?.rejected ?? []
const rowText = (row: DesignRejection) => `${Object.values(row.values).map(value => value ?? 'NULL').join(', ')} – ${row.error}`
// A row whose partner was rejected before says nothing new.
const unexplained = computed(() => props.shown?.rejections.filter(row => !row.findingId && row.followsFrom === null) ?? [])

const formText = ({ highest, violations }: NormalForm) => {
  if (highest === null) return 'Not determined'
  if (!violations.length) return 'No violation found up to BCNF'
  return highest === 'none' ? 'Not in 1NF' : `At most ${highest}, if the dependencies hold`
}

// The service sends no more rows than this for one violation.
const MAX_ROWS = 20
/** The case in the data that shows the violation, with its values. */
const caseText = ({ form, determinant, dependents, rows }: NormalFormViolation) => {
  const values = (columns: string[]) => columns.map(name => `${name} "${rows[0]?.[name] ?? 'NULL'}"`).join(', ')
  if (form === '1NF') return `${values(dependents)} holds several values in one field.`
  const count = `${rows.length < MAX_ROWS ? '' : 'at least '}${rows.length}`
  return `${values(determinant)} always comes with ${values(dependents)}. This is stored in ${count} rows, so a change has to reach all of them.`
}

const selectedId = ref('')
const select = (id: string, place: DesignPlace) => {
  selectedId.value = id
  emit('select', place)
}

const running = ref<DesignCheck['stage'] | null>(null)
const error = ref('')
const check = async (stage: DesignCheck['stage']) => {
  running.value = stage
  error.value = ''
  try {
    await databaseGenerations.checkDesign(props.generationId, stage)
    emit('checked')
  } catch (cause) {
    error.value = (cause as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The design could not be checked.'
  } finally {
    running.value = null
  }
}
</script>
