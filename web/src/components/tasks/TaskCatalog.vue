<template>
  <div class="task-catalog">
    <div class="catalog-toolbar d-flex align-center flex-wrap ga-2">
      <v-text-field :model-value="options.query" :label="searchLabel" prepend-inner-icon="mdi-magnify" variant="outlined" density="compact" clearable hide-details :autofocus="selectable" class="catalog-search" :data-tour="selectable ? undefined : 'task-search'" @update:model-value="updateOptions({ query: $event ?? '' })" />
      <v-btn v-if="filterCount" variant="text" prepend-icon="mdi-filter-remove-outline" @click="clearFilters">Clear filters ({{ filterCount }})</v-btn>
      <v-btn v-if="collectionOrder && options.sortBy.length" variant="text" prepend-icon="mdi-format-list-numbered" @click="updateOptions({ sortBy: [] })">Collection order</v-btn>
    </div>

    <p v-if="selectable" class="catalog-toolbar text-caption text-medium-emphasis my-2" role="status">{{ selectedIds.length }} selected</p>
    <div v-if="$slots['before-table']" class="catalog-before"><slot name="before-table" /></div>
    <div ref="tableRegion" class="catalog-table mt-2" :style="{ '--catalog-width': `${tableWidth}px`, '--catalog-title-offset': `${selectable ? selectWidth : 0}px` }">
      <v-data-table
        v-model="selectedIds"
        v-model:page="options.pagination.page"
        v-model:items-per-page="options.pagination.itemsPerPage"
        :sort-by="options.sortBy"
        :headers="tableHeaders"
        :items="loading ? [] : filteredRows"
        :custom-key-sort="{ name: compareNames }"
        :show-select="selectable"
        select-strategy="all"
        :loading="loading"
        :row-props="rowProps"
        item-value="id"
        item-selectable="selectable"
        fixed-header
        hover
        density="compact"
        @update:sort-by="updateOptions({ sortBy: $event })"
        @click:row="onRowClick"
      >
        <template #colgroup>
          <colgroup>
            <col v-if="selectable" :style="{ width: `${selectWidth}px` }" />
            <col v-for="(header, index) in headers" :key="header.key" :style="{ width: `${widths[index]}px` }" />
          </colgroup>
        </template>
        <template v-for="(header, index) in headers" :key="header.key" #[`header.${header.key}`]="{ column, toggleSort, getSortIcon, isSorted }">
          <div class="catalog-header" data-catalog-fit>
            <button type="button" class="catalog-sort" :title="`Sort by ${column.title}`" @click.stop="toggleSort(column)">
              <span class="catalog-ellipsis">{{ column.title }}</span>
              <v-icon :icon="getSortIcon(column)" :class="{ 'catalog-sort-icon--idle': !isSorted(column) }" size="14" aria-hidden="true" />
            </button>
            <TaskCatalogColumnFilter
              v-if="filterChoices[header.key]"
              :model-value="options.filters[header.key] ?? []"
              :label="`Filter by ${column.title}`"
              :choices="filterChoices[header.key] ?? []"
              :searchable="header.key === 'collections'"
              :tour="!selectable && header.key === 'owner' ? 'task-filters' : undefined"
              @update:model-value="setFilter(header.key, $event)"
            />
          </div>
          <TaskCatalogColumnResize
            v-if="index < headers.length - 1"
            :label="header.title"
            :position="boundaries[index].value"
            :minimum="boundaries[index].minimum"
            :maximum="boundaries[index].maximum"
            @preview="drag = { index, delta: $event }"
            @commit="commitResize(index, $event)"
            @cancel="drag = null"
            @fit="fitColumn(header.key)"
          />
        </template>
        <template #[`header.data-table-select`]="{ allSelected, selectAll }">
          <v-checkbox-btn :model-value="allSelected" :indeterminate="someVisibleSelected && !allSelected" :disabled="busy || !filteredRows.some((row) => row.selectable)" aria-label="Select all matching tasks" @update:model-value="selectAll(Boolean($event))" />
        </template>
        <template #[`item.data-table-select`]="{ item, internalItem, isSelected, toggleSelect }">
          <v-checkbox-btn :model-value="isSelected([internalItem])" :disabled="busy || !item.selectable" :aria-label="`Select ${item.name}`" @click.stop @update:model-value="toggleSelect(internalItem)" />
        </template>
        <template #[`item.name`]="{ item }">
          <div class="catalog-name-cell" data-catalog-fit>
            <button
              v-if="reorderable"
              type="button"
              class="catalog-reorder-handle"
              :aria-label="`Move ${item.name} using the up and down arrow keys`"
              :aria-disabled="!canReorder"
              :tabindex="options.sortBy.length ? -1 : undefined"
              :title="options.sortBy.length ? 'Switch to Collection order to move tasks' : 'Drag to reorder'"
              :draggable="canReorder"
              :data-reorder-handle="item.id"
              @click.stop
              @keydown.up.stop.prevent="moveRowWithKeyboard(item.id, -1)"
              @keydown.down.stop.prevent="moveRowWithKeyboard(item.id, 1)"
            >
              <v-icon icon="mdi-drag-vertical" size="18" aria-hidden="true" />
            </button>
            <button
              v-if="!selectable"
              type="button"
              class="catalog-entry-name catalog-ellipsis"
              :title="item.name"
              :data-task-row="collectionCatalog ? undefined : item.id"
              @click.stop="emit('open', item.entry)"
            >{{ item.name }}</button>
            <span v-else class="catalog-name-text">
              <span class="catalog-entry-name catalog-ellipsis" :title="item.name">{{ item.name }}</span>
              <span v-if="item.hint" class="catalog-ellipsis text-caption text-medium-emphasis">{{ item.hint }}</span>
            </span>
          </div>
        </template>
        <template #[`item.owner`]="{ item }">
          <span class="catalog-owner d-flex align-center ga-1" :title="item.owner" data-catalog-fit>
            <TaskOwnerIcon :kind="item.ownerKind" :icon="rowIcon" :size="18" />
            <span class="catalog-ellipsis" :class="{ 'text-primary-dark': item.ownerKind === 'mine', 'text-medium-gray': item.ownerKind === 'others' }">{{ item.owner }}</span>
          </span>
        </template>
        <template #[`item.visibility`]="{ item }">
          <v-icon :icon="visibilityStates[item.visibility].icon" :color="visibilityStates[item.visibility].color" :title="item.visibility" :aria-label="item.visibility" aria-hidden="false" role="img" size="20" data-catalog-fit />
        </template>
        <template #[`item.release`]="{ item }">
          <v-icon :icon="releaseStates[item.release].icon" :color="releaseStates[item.release].color" :title="item.release" :aria-label="item.release" aria-hidden="false" role="img" size="20" data-catalog-fit />
        </template>
        <template #[`item.collections`]="{ item }">
          <!-- Use the header to size this column. The menu shows the complete names. -->
          <v-menu v-if="item.memberships.length" location="bottom start" open-on-hover open-on-focus open-on-click>
            <template #activator="{ props: menuProps }">
              <button v-bind="menuProps" type="button" class="catalog-memberships" :aria-label="`Collections: ${item.collections}`" @click.stop>
                <v-chip :color="taskOwners[ownerKind(item.memberships[0])].color" size="small" variant="tonal" class="catalog-collection-chip">
                  <span class="catalog-ellipsis">{{ item.memberships[0].name }}</span>
                </v-chip>
                <v-chip v-if="item.memberships.length > 1" size="small" variant="tonal" class="flex-shrink-0">+{{ item.memberships.length - 1 }}</v-chip>
              </button>
            </template>
            <v-list density="compact" max-height="280" max-width="360" class="overflow-y-auto">
              <v-list-item v-for="collection in item.memberships" :key="collection.id">
                <v-chip :color="taskOwners[ownerKind(collection)].color" size="small" variant="tonal" class="catalog-membership-menu-chip" :title="collection.name" :aria-label="`${collection.name}, ${taskOwners[ownerKind(collection)].label}`">{{ collection.name }}</v-chip>
              </v-list-item>
            </v-list>
          </v-menu>
          <span v-else class="text-medium-emphasis catalog-ellipsis">{{ assignments ? 'None' : 'Unavailable' }}</span>
        </template>
        <template #[`item.tasks`]="{ item }">
          <span title="Includes archived tasks" class="catalog-ellipsis" data-catalog-fit>{{ item.tasks }}</span>
        </template>
        <template #[`item.date`]="{ item }"><span :title="formatDate(item.date)" class="catalog-ellipsis" data-catalog-fit>{{ formatDate(item.date) }}</span></template>
        <template #[`item.favorite`]="{ item }">
          <span data-catalog-fit><TaskFavoriteButton :item-name="item.name" :favorite="item.favorite" @toggle="emit('toggle-favorite', item.id)" /></span>
        </template>
        <template #no-data>
          <div class="text-center pa-4">
            <p class="text-medium-emphasis mb-2">{{ searchTerm || filterCount ? `No ${itemLabel} match.` : emptyMessage }}</p>
            <v-btn v-if="searchTerm" variant="text" @click="updateOptions({ query: '' })">Clear search</v-btn>
            <v-btn v-if="filterCount" variant="text" @click="clearFilters">Clear filters</v-btn>
            <slot v-if="!searchTerm && !filterCount" name="empty-action" />
          </div>
        </template>
      </v-data-table>
    </div>
  </div>
</template>

<script lang="ts">
import { reactive } from 'vue'

export type TaskCatalogSort = 'collection' | 'name' | 'newest'
interface CatalogSortItem {
  key: string
  order?: boolean | 'asc' | 'desc'
}

export interface TaskCatalogOptions {
  query: string
  filters: Record<string, string[]>
  sortBy: readonly CatalogSortItem[]
  columnWidths: Record<string, number>
  pagination: { page: number; itemsPerPage: number }
}

export const taskCatalogOptions = (sort: TaskCatalogSort = 'name'): TaskCatalogOptions => ({
  query: '',
  filters: {},
  sortBy: sort === 'collection' ? [] : sort === 'newest' ? [{ key: 'date', order: 'desc' }] : [{ key: 'name', order: 'asc' }],
  columnWidths: {},
  pagination: reactive({ page: 1, itemsPerPage: -1 })
})
</script>

<script setup lang="ts" generic="T extends Task | TaskCollection">
import { computed, nextTick, onMounted, shallowRef, watch } from 'vue'
import type { Task, TaskCollection } from '@/services/api/types/task'
import TaskCatalogColumnFilter, { type CatalogFilterChoice } from './TaskCatalogColumnFilter.vue'
import TaskCatalogColumnResize from './TaskCatalogColumnResize.vue'
import TaskFavoriteButton from './TaskFavoriteButton.vue'
import TaskOwnerIcon, { taskOwners, type TaskOwnerKind } from './TaskOwnerIcon.vue'
import { catalogBoundary, fillCatalogWidth, moveCatalogBoundary } from './taskCatalogWidths'
import { taskStatusIcons } from './taskStatusIcons'

const props = withDefaults(defineProps<{
  items: T[]
  ownerKind: (item: { ownerId: string }) => TaskOwnerKind
  ownerLabel: (ownerId: string) => string
  favoriteIds?: string[]
  recentTaskId?: string | null
  assignments?: ReadonlyMap<string, TaskCollection[]>
  collections?: TaskCollection[]
  collectionOrder?: boolean
  reorderable?: boolean
  reordering?: boolean
  collectionCatalog?: boolean
  archived?: boolean
  selectable?: boolean
  /** Second line below the name in selectable mode. */
  rowHint?: (item: T) => string | undefined
  rowDisabled?: (item: T) => boolean
  busy?: boolean
  loading?: boolean
  searchLabel?: string
  emptyMessage?: string
}>(), {
  favoriteIds: () => [],
  collections: () => [],
  searchLabel: 'Search tasks',
  emptyMessage: 'No tasks yet.'
})

const options = defineModel<TaskCatalogOptions>('options', { default: () => taskCatalogOptions() })
const selectedIds = defineModel<string[]>({ default: () => [] })
const emit = defineEmits<{ open: [item: T]; reorder: [ids: string[]]; 'toggle-favorite': [id: string] }>()

const rowIcon = computed(() => props.collectionCatalog ? 'mdi-folder-outline' : 'mdi-clipboard-text-outline')
const itemLabel = computed(() => props.collectionCatalog ? 'collections' : 'tasks')
const headers = computed(() => [
  { title: props.collectionCatalog ? 'Collection' : 'Task', key: 'name', preferredWidth: 184 },
  { title: 'Owner', key: 'owner', preferredWidth: 148 },
  ...(props.collectionCatalog ? [{ title: 'Tasks', key: 'tasks', preferredWidth: 92 }] : [
    { title: 'Catalog', key: 'visibility', preferredWidth: 110 },
    { title: 'Status', key: 'release', preferredWidth: 104 },
    { title: 'Collections', key: 'collections', preferredWidth: 156 }
  ]),
  { title: props.archived ? 'Archived' : 'Created', key: 'date', preferredWidth: 108 },
  ...(props.selectable ? [] : [{ title: 'Favorite', key: 'favorite', preferredWidth: 106 }])
].map((header) => {
  const sort = options.value.sortBy.find(({ key }) => key === header.key)
  const direction = sort?.order === 'desc' ? 'descending' : 'ascending'
  const pinned = header.key === 'name' ? 'catalog-pinned-title' : undefined
  return {
    ...header,
    sortable: true,
    headerProps: { class: ['catalog-resizable-header', pinned], 'aria-sort': sort ? direction : undefined, 'data-catalog-column': header.key },
    cellProps: { class: pinned, 'data-catalog-column': header.key }
  }
}))
const tableHeaders = computed(() => props.selectable ? [{
  key: 'data-table-select',
  headerProps: { class: 'catalog-pinned-select' },
  cellProps: { class: 'catalog-pinned-select' }
}, ...headers.value] : headers.value)

const tableRegion = shallowRef<HTMLElement | null>(null)
const scrollport = shallowRef<HTMLElement | null>(null)
const availableWidth = shallowRef(0)
const fittedWidths = shallowRef<Record<string, number>>({})
const drag = shallowRef<{ index: number; delta: number } | null>(null)
const minimumFit = 72
const maximumFit = 720
const selectWidth = 48
const checkboxWidth = computed(() => props.selectable ? selectWidth : 0)
const columnSpace = computed(() => availableWidth.value - checkboxWidth.value)
const minimums = computed(() => {
  const minimums = headers.value.map(({ key, preferredWidth }) => fittedWidths.value[key] ?? preferredWidth)
  if (columnSpace.value > 0 && minimums.reduce((sum, width) => sum + width, 0) > columnSpace.value) {
    // Keep room beside the pinned title when the remaining columns have to scroll.
    const pinnedLimit = Math.max(minimumFit, Math.floor(columnSpace.value * 0.45))
    minimums[0] = Math.min(minimums[0], pinnedLimit)
  }
  return minimums
})
const baseWidths = computed(() => fillCatalogWidth(columnSpace.value, minimums.value,
  headers.value.map(({ key }, index) => options.value.columnWidths[key] ?? minimums.value[index])
))
const widths = computed(() => drag.value
  ? moveCatalogBoundary(baseWidths.value, minimums.value, drag.value.index, drag.value.delta)
  : baseWidths.value
)
const boundaries = computed(() => widths.value.slice(0, -1).map((_, index) => catalogBoundary(widths.value, minimums.value, index)))
const tableWidth = computed(() => widths.value.reduce((sum, width) => sum + width, checkboxWidth.value))

const commitResize = (index: number, delta: number) => {
  drag.value = null
  const original = baseWidths.value
  const resized = moveCatalogBoundary(original, minimums.value, index, delta)
  if (resized.every((width, column) => width === original[column])) return
  const columnWidths = { ...options.value.columnWidths }
  headers.value.slice(1).forEach(({ key }, offset) => {
    const index = offset + 1
    if (resized[index] !== original[index]) columnWidths[key] = resized[index]
  })
  updateOptions({ columnWidths })
}
const measureColumns = () => {
  const region = tableRegion.value
  if (!region?.clientWidth) return
  const measure = document.createElement('div')
  measure.className = 'catalog-fit-measure'
  measure.setAttribute('inert', '')
  const samples = new Map(headers.value.map(({ key }) => {
    const sample = document.createElement('div')
    measure.append(sample)
    return [key, sample]
  }))
  for (const cell of region.querySelectorAll<HTMLElement>('[data-catalog-column]')) {
    const content = cell.querySelector('[data-catalog-fit]')
    const sample = samples.get(cell.dataset.catalogColumn ?? '')
    if (!sample || !content) continue
    const item = document.createElement('div')
    const style = getComputedStyle(cell)
    item.style.font = style.font
    item.style.paddingInline = `${style.paddingInlineStart} ${style.paddingInlineEnd}`
    item.append(content.cloneNode(true))
    sample.append(item)
  }
  region.append(measure)
  fittedWidths.value = Object.fromEntries([...samples].map(([key, sample]) => {
    const width = sample.offsetWidth + 2
    return [key, Math.min(maximumFit, Math.max(minimumFit, width))]
  }))
  measure.remove()
}
const fitColumn = (key: string) => {
  measureColumns()
  const columnWidths = { ...options.value.columnWidths }
  delete columnWidths[key]
  updateOptions({ columnWidths })
}
watch(tableRegion, (region, _, onCleanup) => {
  const viewport = region?.querySelector<HTMLElement>('.v-table__wrapper')
  if (!viewport) return
  scrollport.value = viewport
  viewport.tabIndex = 0
  viewport.setAttribute('role', 'region')
  viewport.setAttribute('aria-label', props.collectionCatalog ? 'Collections table' : 'Tasks table')
  const updateWidth = (width: number) => {
    const wasHidden = !availableWidth.value
    availableWidth.value = Math.min(viewport.clientWidth, Math.floor(width))
    if (wasHidden && availableWidth.value) measureColumns()
  }
  const observer = new ResizeObserver(([entry]) => updateWidth(entry.contentRect.width))
  observer.observe(viewport)
  updateWidth(viewport.clientWidth)
  onCleanup(() => {
    observer.disconnect()
    scrollport.value = null
  })
}, { flush: 'post' })
watch([() => options.value.pagination.page, () => options.value.pagination.itemsPerPage], () => {
  if (scrollport.value) scrollport.value.scrollTop = 0
}, { flush: 'post' })
onMounted(() => { void document.fonts.ready.then(measureColumns) })

const visibilityStates = {
  'Not in the catalog': { icon: taskStatusIcons.lock, color: 'warning' },
  'In the catalog': { icon: taskStatusIcons.public, color: 'primary-dark' }
}
const releaseStates = {
  Draft: { icon: taskStatusIcons.edit_document, color: 'medium-gray' },
  Published: { icon: taskStatusIcons.rocket_launch, color: 'primary-dark' },
  'Unpublished changes': { icon: taskStatusIcons.difference, color: 'warning' }
}
const noCollection = 'none'
const collectionChoices = computed(() => {
  const counts = new Map<string, number>()
  for (const { name } of props.collections) counts.set(name, (counts.get(name) ?? 0) + 1)
  return props.collections.map(({ id, name, ownerId }) => ({
    value: id,
    title: (counts.get(name) ?? 0) > 1 ? `${name} · ${props.ownerLabel(ownerId)}` : name
  }))
})
const filterChoices = computed<Record<string, CatalogFilterChoice[]>>(() => ({
  owner: Object.entries(taskOwners).map(([value, owner]) => ({ value, title: owner.label })),
  visibility: Object.entries(visibilityStates).map(([value, state]) => ({ value, title: value, ...state })),
  release: Object.entries(releaseStates).map(([value, state]) => ({ value, title: value, ...state })),
  tasks: [{ value: 'assigned', title: 'With tasks' }, { value: 'empty', title: 'Empty' }],
  ...(props.assignments ? {
    collections: [{ value: noCollection, title: 'Without a collection' }, ...collectionChoices.value]
  } : {}),
  favorite: [{ value: 'yes', title: 'Favorites' }, { value: 'no', title: 'Not favorites' }]
}))
const filterCount = computed(() => Object.values(options.value.filters).filter((values) => values.length).length)
const updateOptions = (changes: Partial<TaskCatalogOptions>) => {
  const next = { ...options.value, ...changes }
  if ('query' in changes || 'filters' in changes) next.pagination.page = 1
  options.value = next
}
const clearFilters = () => updateOptions({ filters: {} })
const setFilter = (key: string, values: string[]) => updateOptions({ filters: { ...options.value.filters, [key]: values } })
const searchTerm = computed(() => options.value.query.trim().toLocaleLowerCase())
const dateFormatter = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const formatDate = (date: number) => Number.isFinite(date) ? dateFormatter.format(date) : '—'
const compareNames = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare
const isCollection = (item: Task | TaskCollection): item is TaskCollection => 'taskIds' in item
const taskFromEntry = (item: Task | TaskCollection): Task | null => isCollection(item) ? null : item

const rows = computed(() => {
  const favorites = new Set(props.favoriteIds)
  return props.items.map((entry) => {
    const task = taskFromEntry(entry)
    const ownerKind = props.ownerKind(entry)
    const memberships = props.assignments?.get(entry.id) ?? []
    const visibility: keyof typeof visibilityStates = task?.visibility === 'published' ? 'In the catalog' : 'Not in the catalog'
    const release: keyof typeof releaseStates = !task?.latestReleaseId ? 'Draft' : task.latestVersionId === task.latestReleaseId ? 'Published' : 'Unpublished changes'
    const tasks = isCollection(entry) ? entry.taskIds.length : 0
    const favorite = favorites.has(entry.id)
    return {
      entry, id: entry.id, name: entry.name, ownerKind, owner: props.ownerLabel(entry.ownerId),
      visibility, release, tasks, memberships, collections: memberships.map(({ name }) => name).join(', '),
      date: Date.parse(task?.archivedAt ?? entry.createdAt),
      favorite,
      hint: props.rowHint?.(entry),
      selectable: !props.rowDisabled?.(entry),
      filterValues: {
        owner: [ownerKind], visibility: [visibility], release: [release],
        tasks: [tasks ? 'assigned' : 'empty'], favorite: [favorite ? 'yes' : 'no'],
        collections: memberships.length ? memberships.map(({ id }) => id) : [noCollection]
      } as Record<string, string[]>
    }
  })
})
type CatalogRow = (typeof rows.value)[number]
const filteredRows = computed(() => {
  const activeFilters = Object.entries(options.value.filters).filter(([key, values]) => values.length && filterChoices.value[key])
  return rows.value.filter((row) => row.name.toLocaleLowerCase().includes(searchTerm.value) &&
    activeFilters.every(([key, choices]) => choices.some((choice) => row.filterValues[key]?.includes(choice)))
  )
})
watch([tableRegion, filteredRows, () => props.loading, () => props.archived], (_, __, onCleanup) => {
  const frame = requestAnimationFrame(measureColumns)
  onCleanup(() => cancelAnimationFrame(frame))
}, { flush: 'post' })
const someVisibleSelected = computed(() => {
  const selected = new Set(selectedIds.value)
  return filteredRows.value.some(({ id }) => selected.has(id))
})
const pageRows = computed(() => {
  const { page, itemsPerPage } = options.value.pagination
  if (itemsPerPage < 0) return filteredRows.value
  const start = (page - 1) * itemsPerPage
  return filteredRows.value.slice(start, start + itemsPerPage)
})
const canReorder = computed(() => props.reorderable && !props.reordering && !props.loading && !options.value.sortBy.length && pageRows.value.length > 1)
const rowDrag = shallowRef<{ source: string; target?: string; after?: boolean } | null>(null)

const startRowDrag = (event: DragEvent, id: string) => {
  if (!canReorder.value || !event.dataTransfer) {
    event.preventDefault()
    return
  }
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', id)
  const row = (event.currentTarget as HTMLElement).closest('tr')
  if (row) event.dataTransfer.setDragImage(row, 18, row.offsetHeight / 2)
  rowDrag.value = { source: id }
}
const afterRowCenter = (event: DragEvent) => {
  const { top, height } = (event.currentTarget as HTMLElement).getBoundingClientRect()
  return event.clientY > top + height / 2
}
const dragOverRow = (event: DragEvent, id: string) => {
  const drag = rowDrag.value
  if (!drag || !canReorder.value) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  const target = id === drag.source ? undefined : id
  const after = afterRowCenter(event)
  if (target !== drag.target || after !== drag.after) rowDrag.value = { source: drag.source, target, after }
}
const dropOnRow = (event: DragEvent, id: string) => {
  const drag = rowDrag.value
  rowDrag.value = null
  if (!drag || !canReorder.value) return
  event.preventDefault()
  moveRow(drag.source, id, afterRowCenter(event))
}
const moveRow = (source: string, target: string, after: boolean) => {
  if (source === target) return
  const original = pageRows.value.map(({ id }) => id)
  if (!original.includes(source) || !original.includes(target)) return
  const ordered = original.filter((id) => id !== source)
  ordered.splice(ordered.indexOf(target) + Number(after), 0, source)
  if (ordered.some((id, index) => id !== original[index])) emit('reorder', ordered)
}
const moveRowWithKeyboard = async (id: string, offset: -1 | 1) => {
  if (!canReorder.value) return
  const index = pageRows.value.findIndex((row) => row.id === id)
  const target = pageRows.value[index + offset]
  if (index < 0 || !target) return
  moveRow(id, target.id, offset > 0)
  await nextTick()
  tableRegion.value?.querySelector<HTMLElement>(`[data-reorder-handle="${id}"]`)?.focus()
}
const rowProps = ({ item }: { item: CatalogRow }) => ({
  class: {
    'catalog-recent-row': props.recentTaskId === item.id,
    'catalog-drop-before': rowDrag.value?.target === item.id && !rowDrag.value.after,
    'catalog-drop-after': rowDrag.value?.target === item.id && rowDrag.value.after
  },
  ...(props.reorderable ? {
    draggable: canReorder.value,
    onDragstart: (event: DragEvent) => startRowDrag(event, item.id),
    onDragend: () => { rowDrag.value = null },
    onDragover: (event: DragEvent) => dragOverRow(event, item.id),
    onDrop: (event: DragEvent) => dropOnRow(event, item.id)
  } : {})
})
const onRowClick = (_event: Event, { item }: { item: CatalogRow }) => {
  if (!props.selectable) emit('open', item.entry)
  else if (!props.busy && item.selectable) selectedIds.value = selectedIds.value.includes(item.id)
    ? selectedIds.value.filter((id) => id !== item.id)
    : [...selectedIds.value, item.id]
}
</script>

<style scoped>
.task-catalog,
.catalog-table {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.catalog-toolbar {
  flex-shrink: 0;
}
.catalog-before {
  max-height: min(25dvh, 180px);
  overflow: auto;
}
.catalog-search {
  flex: 1 1 200px;
}
.catalog-table :deep(.v-data-table) {
  flex: 1 1 auto;
  min-height: 0;
}
.catalog-table :deep(.v-table__wrapper) {
  min-height: 0;
  scrollbar-gutter: stable;
}
.catalog-table :deep(.v-data-table-footer) {
  flex-shrink: 0;
}
.catalog-table :deep(.v-table--fixed-header > .v-table__wrapper > table > thead) {
  z-index: 4;
}
.catalog-table :deep(.v-table__wrapper > table) {
  width: var(--catalog-width);
  table-layout: fixed;
}
.catalog-table :deep(.v-table .v-table__wrapper > table > :is(thead, tbody) > tr > :is(th, td)) {
  padding-inline: 8px 12px;
}
.catalog-table :deep(.catalog-resizable-header) {
  position: relative;
}
.catalog-table :deep(.v-table > .v-table__wrapper > table > :is(thead, tbody) > tr > :is(.catalog-pinned-title, .catalog-pinned-select)) {
  position: sticky;
  z-index: 2;
  background-color: rgb(var(--v-theme-surface));
}
.catalog-table :deep(.catalog-pinned-title) {
  inset-inline-start: var(--catalog-title-offset);
}
.catalog-table :deep(.catalog-pinned-select) {
  inset-inline-start: 0;
}
.catalog-table :deep(th:is(.catalog-pinned-title, .catalog-pinned-select)) {
  z-index: 3;
}
.catalog-table :deep(.catalog-recent-row > :is(.catalog-pinned-title, .catalog-pinned-select)) {
  background-image: linear-gradient(rgba(var(--v-theme-primary), 0.1), rgba(var(--v-theme-primary), 0.1));
}
.catalog-header,
.catalog-sort {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
  max-width: 100%;
}
.catalog-sort-icon--idle {
  opacity: 0.4;
}
.catalog-entry-name {
  text-align: start;
  font-weight: 500;
}
.catalog-name-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.catalog-name-cell {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.catalog-reorder-handle {
  flex: 0 0 24px;
  min-height: 28px;
  color: rgba(var(--v-theme-on-surface), 0.32);
  cursor: grab;
}
.catalog-reorder-handle[aria-disabled='true'] {
  cursor: default;
}
.catalog-reorder-handle:not([aria-disabled='true']):is(:hover, :focus-visible) {
  color: rgb(var(--v-theme-primary-dark));
}
.catalog-reorder-handle[draggable='true']:active {
  cursor: grabbing;
}
.catalog-table :deep(.catalog-drop-before > td) {
  box-shadow: inset 0 2px rgb(var(--v-theme-primary-dark));
}
.catalog-table :deep(.catalog-drop-after > td) {
  box-shadow: inset 0 -2px rgb(var(--v-theme-primary-dark));
}
.catalog-ellipsis {
  display: block;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.catalog-memberships {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  max-width: 100%;
}
.catalog-collection-chip,
.catalog-collection-chip :deep(.v-chip__content) {
  min-width: 0;
  max-width: 100%;
}
.catalog-membership-menu-chip {
  height: auto;
  min-height: 24px;
  white-space: normal;
  overflow-wrap: anywhere;
}
.catalog-membership-menu-chip :deep(.v-chip__content) {
  min-width: 0;
  white-space: normal;
}
.catalog-table :deep(.catalog-fit-measure) {
  position: fixed;
  top: 0;
  left: -10000px;
  width: max-content;
  visibility: hidden;
}
.catalog-table :deep(.catalog-fit-measure > div) {
  width: max-content;
}
.catalog-table :deep(.catalog-fit-measure :is(.catalog-ellipsis, .catalog-header, .catalog-sort)) {
  max-width: none;
  overflow: visible;
}
.task-catalog :deep(.v-data-table__tr--clickable) {
  cursor: pointer;
}
.task-catalog :deep(.catalog-recent-row) {
  background: rgba(var(--v-theme-primary), 0.1);
}
</style>
