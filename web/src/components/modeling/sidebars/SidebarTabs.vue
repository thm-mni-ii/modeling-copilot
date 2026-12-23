<template>
  <v-tabs :model-value="modelValue" density="compact" height="34" color="primary" :show-arrows="!iconsOnly" :grow="iconsOnly" :class="['sidebar-tabs', { 'sidebar-tabs--icons': iconsOnly }]" :aria-label="ariaLabel" @update:model-value="updateValue">
    <v-tab v-for="tab in tabs" :key="tab.value" :value="tab.value" :prepend-icon="iconsOnly ? undefined : tab.icon" :title="describe(tab)" :aria-label="describe(tab)" :data-tour="`sidebar-tab-${tab.value}`" min-width="0">
      <v-badge v-if="iconsOnly && tab.notice" :content="tab.badge?.count ?? '!'" :max="99" :color="tab.badge?.color ?? 'warning'"><v-icon :icon="tab.icon" /></v-badge>
      <v-icon v-else-if="iconsOnly" :icon="tab.icon" />
      <template v-else>{{ tab.label }}</template>
    </v-tab>
  </v-tabs>
</template>

<script setup lang="ts">
export interface SidebarTabItem {
  value: string
  icon: string
  label: string
  /** Marks the tab as needing attention; shown as a badge in icon tabs and named in the tooltip. */
  notice?: string
  /** Count and color of the badge instead of the warning sign. */
  badge?: { count: number; color: string }
}

const describe = (tab: SidebarTabItem) => (tab.notice ? `${tab.label}: ${tab.notice}` : tab.label)

withDefaults(
  defineProps<{
    modelValue: string
    tabs: SidebarTabItem[]
    ariaLabel?: string
    iconsOnly?: boolean
  }>(),
  { ariaLabel: 'Sidebar sections', iconsOnly: false }
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const updateValue = (value: unknown) => {
  if (typeof value === 'string') emit('update:modelValue', value)
}
</script>

<style scoped>
.sidebar-tabs {
  width: 100%;
  min-width: 0;
}

/* min-width steht als Prop am v-tab: inline gewinnt gegen ".v-tab.v-tab.v-btn { min-width: 90px }", gleich in welcher Reihenfolge die Stylesheets laden. */
.sidebar-tabs :deep(.v-tab) {
  padding: 0 9px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: normal;
  text-transform: none;
}

.sidebar-tabs--icons :deep(.v-tab) {
  flex: 1 1 0;
  max-width: none;
  padding: 0;
}
</style>
