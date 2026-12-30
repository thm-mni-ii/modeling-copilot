<template>
  <v-container fluid class="pa-3 task-view-container">
    <div class="d-flex align-center mb-3 ga-2">
      <div>
        <h1 class="text-h5">Tasks</h1>
      </div>
      <v-spacer />
      <span data-tour="task-tour-button">
        <TourList ref="tourPlan" :tour-ids="tourIds" locale="en" title="Task tours" subtitle="Click a tour to start it." label="Open the tour plan" :show-badge="false" />
      </span>
      <div class="tour-anchor">
        <v-btn data-tour="task-new" prepend-icon="mdi-plus" color="primary" :disabled="loadingLists.active || creating || saving || taskActionBusy" @click="openCreate">New task</v-btn>
        <TourBeacon tour-id="tasks-static" class="tour-corner" />
      </div>
    </div>

    <div class="task-layout">
      <nav class="task-sidebar" aria-label="Task navigation" data-tour="task-sidebar">
        <v-list density="compact" nav data-tour="task-tabs">
          <v-list-item title="All Tasks" prepend-icon="mdi-format-list-bulleted" :active="view === 'all'" :aria-current="view === 'all' ? 'page' : undefined" @click="navigate('all')" />
          <v-list-item title="Favorites" prepend-icon="mdi-star-outline" :active="view === 'favorites'" :aria-current="view === 'favorites' ? 'page' : undefined" @click="navigate('favorites')" />
          <v-divider class="my-2" />
          <div class="d-flex align-center justify-space-between px-3 mb-1">
            <h2 class="text-subtitle-2">Collections</h2>
            <v-btn data-tour="task-new-collection" icon="mdi-plus" size="small" variant="text" title="New collection" aria-label="New collection" @click="openCollectionName()" />
          </div>
          <v-list-item v-for="collection in sidebarCollections" :key="collection.id" :title="collection.name" :active="view === collection.id" :aria-current="view === collection.id ? 'page' : undefined" @click="navigate(collection.id)">
            <template #prepend><TaskOwnerIcon :kind="ownerKind(collection)" icon="mdi-folder-outline" class="mr-3" /></template>
            <template v-if="isFavoriteCollection(collection.id)" #append><v-icon icon="mdi-star" size="16" title="Favorite" /></template>
          </v-list-item>
          <v-list-item title="All collections" prepend-icon="mdi-folder-multiple-outline" :active="view === 'collections'" :aria-current="view === 'collections' ? 'page' : undefined" @click="navigate('collections')" />
          <v-list-item v-if="collectionLoadError" title="Retry loading collections" prepend-icon="mdi-refresh" @click="loadCollections" />
          <v-divider class="my-2" />
          <v-list-item title="Archive" prepend-icon="mdi-archive-outline" :active="view === 'archive'" :aria-current="view === 'archive' ? 'page' : undefined" @click="navigate('archive')" />
        </v-list>
      </nav>

      <v-card v-if="!currentTask" class="task-panel" :class="{ 'task-catalog-panel': !listError }" variant="outlined" data-tour="task-editor">
        <header class="task-panel-header">
          <v-btn v-if="selectedCollection || routeTaskError" variant="text" prepend-icon="mdi-arrow-left" class="mb-2" :disabled="reorderBusy" @click="routeTaskError ? backToList() : navigate('collections')">{{ routeTaskError ? 'Back to tasks' : 'Back to collections' }}</v-btn>
          <div class="d-flex align-center flex-wrap ga-2">
            <div class="task-heading">
              <h2 ref="panelHeading" tabindex="-1" class="text-h6">{{ viewTitle }}</h2>
              <p v-if="selectedCollection" class="text-body-2 text-medium-emphasis mb-0">{{ ownerLabel(selectedCollection.ownerId) }}</p>
            </div>
            <v-spacer />
            <v-btn v-if="editableCollection" prepend-icon="mdi-playlist-plus" variant="tonal" :disabled="loading || !!listError || reorderBusy" @click="openTaskPicker(editableCollection)">Add existing tasks</v-btn>
            <v-menu v-if="selectedCollection" location="bottom end">
              <template #activator="{ props: menuProps }">
                <v-btn v-bind="menuProps" icon="mdi-dots-vertical" variant="text" :disabled="reorderBusy" aria-label="Collection actions" />
              </template>
              <v-list density="compact">
                <v-list-item :title="isFavoriteCollection(selectedCollection.id) ? 'Remove from favorites' : 'Add to favorites'" @click="toggleFavorite('collections', selectedCollection.id)" />
                <v-list-item title="Duplicate collection" @click="openCollectionName({ source: selectedCollection })" />
                <template v-if="editableCollection">
                  <v-list-item title="Rename collection" @click="openCollectionName({ collection: editableCollection })" />
                  <v-list-item title="Delete collection" @click="collectionToDelete = editableCollection" />
                </template>
              </v-list>
            </v-menu>
          </div>
        </header>
        <v-divider />
        <div ref="panelBody" class="task-panel-body" data-tour="task-list">
          <v-alert v-if="listError" type="error" variant="tonal" class="ma-4" role="alert">
            {{ listError }}
            <v-btn variant="text" size="small" @click="retryList">Retry</v-btn>
          </v-alert>
          <TaskCatalog
            v-else-if="view === 'collections'"
            v-model:options="catalogOptions"
            class="pa-4"
            :items="collections"
            :owner-kind="ownerKind"
            :owner-label="ownerLabel"
            :favorite-ids="favorites.collectionIds"
            search-label="Search collections"
            empty-message="No collections yet."
            collection-catalog
            @open="navigate($event.id)"
            @toggle-favorite="toggleFavorite('collections', $event)"
          />
          <TaskCatalog
            v-else
            :key="view"
            v-model:options="catalogOptions"
            class="pa-4"
            :items="catalogTasks"
            :owner-kind="ownerKind"
            :owner-label="ownerLabel"
            :favorite-ids="favorites.taskIds"
            :recent-task-id="returnTaskId"
            :assignments="collectionLoadError ? undefined : assignmentsByTask"
            :collections="collections"
            :collection-order="!!selectedCollection"
            :reorderable="!!editableCollection"
            :reordering="reorderBusy"
            :archived="view === 'archive'"
            :search-label="searchLabel"
            :loading="loading"
            :empty-message="emptyMessage"
            @open="navigateToTask"
            @reorder="saveOrder"
            @toggle-favorite="toggleFavorite('tasks', $event)"
          >
            <template v-if="visibleCollections.length" #before-table>
              <v-list density="compact" class="mb-2">
                <v-list-subheader>Collections</v-list-subheader>
                <v-list-item v-for="collection in visibleCollections" :key="collection.id" :title="collection.name" :subtitle="ownerLabel(collection.ownerId)" @click="navigate(collection.id)">
                  <template #prepend><TaskOwnerIcon :kind="ownerKind(collection)" icon="mdi-folder-outline" class="mr-3" /></template>
                  <template #append><v-icon icon="mdi-chevron-right" size="20" /></template>
                </v-list-item>
              </v-list>
              <v-divider />
            </template>
            <template #empty-action>
              <v-btn v-if="view === 'all'" variant="text" prepend-icon="mdi-plus" @click="openCreate">New task</v-btn>
            </template>
          </TaskCatalog>
        </div>
      </v-card>

      <v-card v-else class="task-panel" variant="outlined" data-tour="task-editor">
        <header class="task-panel-header">
          <v-btn variant="text" prepend-icon="mdi-arrow-left" class="mb-2 task-back" :disabled="saving || taskActionBusy" @click="backToList">Back to tasks</v-btn>
          <div class="d-flex flex-wrap align-center ga-2">
            <h2 ref="panelHeading" tabindex="-1" class="text-h6 task-heading">{{ currentTask.name }}</h2>
            <v-btn v-if="currentTask.archivedAt" color="primary" variant="flat" prepend-icon="mdi-archive-arrow-up-outline" :loading="taskActionBusy" @click="toggleArchiveTask">Restore task</v-btn>
            <template v-else>
              <v-btn prepend-icon="mdi-folder-outline" variant="text" :disabled="editorBusy || !!taskError" @click="openCollectionPicker(currentTask)">Collections</v-btn>
              <v-btn data-tour="task-release" variant="text" :disabled="!canPublish" @click="openPublish">Publish…</v-btn>
              <v-btn data-tour="task-checkpoint" color="primary" variant="flat" :loading="saving" :disabled="!canSaveCheckpoint" @click="saveVersion('checkpoint')">Save changes</v-btn>
              <TaskFavoriteButton :item-name="currentTask.name" :favorite="favorites.taskIds.includes(currentTask.id)" @toggle="toggleFavorite('tasks', currentTask.id)" />
              <v-btn data-tour="task-archive" icon="mdi-archive-arrow-down-outline" size="small" variant="text" title="Archive task" aria-label="Archive task" :disabled="editorBusy || taskActionBusy" @click="toggleArchiveTask" />
            </template>
          </div>
          <p class="text-body-2 text-medium-emphasis mt-1 mb-0" role="status">
            {{ taskStatus(currentTask) }} · {{ ownerLabel(currentTask.ownerId) }}<template v-if="editorDirty"> · Unsaved changes</template>
          </p>
          <v-tabs v-model="editorTab" density="compact" class="mt-2" aria-label="Task editor sections">
            <v-tab id="task-text-tab" aria-controls="task-text-panel" value="task">Task</v-tab>
            <v-tab id="task-solution-tab" aria-controls="task-solution-panel" value="solution" data-tour="task-solution-tab">Solution</v-tab>
            <v-tab id="task-variants-tab" aria-controls="task-variants-panel" value="variants" data-tour="task-variants-tab">Variants<span v-if="variants.length" class="ml-1">({{ variants.length }})</span></v-tab>
            <v-tab id="task-publish-tab" aria-controls="task-publish-panel" value="publish" data-tour="task-publish-tab">Publish</v-tab>
          </v-tabs>
        </header>
        <v-divider />
        <v-progress-linear v-if="editorBusy" indeterminate color="primary" />
        <div ref="panelBody" class="task-panel-body">
          <v-alert v-if="taskError" type="error" variant="tonal" class="ma-4" role="alert">
            {{ taskError }}
            <v-btn variant="text" size="small" @click="retryTask">Retry</v-btn>
          </v-alert>
          <template v-else>
            <v-alert v-if="historicalVersion" variant="tonal" density="compact" class="mx-4 mt-4">
              Viewing an earlier state{{ currentVersion ? `: ${versionLabel(currentVersion)}` : '' }}.
              <v-btn variant="text" size="small" @click="selectVersion(currentTask.latestVersionId)">Return to the latest state</v-btn>
              <v-btn v-if="!currentTask.archivedAt" variant="text" size="small" @click="useVersionAsDraft">Use as draft</v-btn>
            </v-alert>
            <section v-show="editorTab === 'task' && !versionLoading" id="task-text-panel" role="tabpanel" aria-labelledby="task-text-tab" class="task-editor-section">
              <v-text-field v-if="!readOnlyTask" v-model="titleModel" data-tour="task-name" label="Task name" density="compact" variant="outlined" :readonly="saving" hide-details="auto" :error-messages="!titleModel.trim() ? 'Enter a task name.' : nameError" @update:model-value="nameError = ''" />
              <div class="task-setting-field" data-tour="task-setting-languages">
                <span id="task-workspace-languages-label" class="task-setting-field__label">Modeling languages</span>
                <v-select v-model="selectedLanguageKeys" :items="languageOptions" aria-labelledby="task-workspace-languages-label" :readonly="readOnlyTask || saving" multiple chips :closable-chips="!readOnlyTask && !saving" density="compact" variant="outlined" hide-details @update:model-value="loadSelectedLanguages" />
              </div>
              <p class="text-caption text-medium-emphasis mb-0">Write the plain task here. A version with highlighted or linked terms is a variant with its own text.</p>
              <TaskRichEditor ref="richEditor" v-model="contentModel" :readonly="readOnlyTask || saving" data-tour="task-text" :element-options="elementOptions" :connection-options="connectionOptions" class="task-rich-editor" />
              <fieldset class="task-settings-fields" :disabled="readOnlyTask || saving">
                <div class="task-behavior-field" data-tour="task-setting-behaviour">
                  <span id="task-modeling-behavior-label" class="task-setting-field__label">Support while modeling</span>
                  <AutonomyControls :mode="autonomyMode" :disabled="readOnlyTask || saving" :connection-preview-allowed="connectionPreviewAllowed" @update:mode="autonomyMode = $event" @update:connection-preview-allowed="connectionPreviewAllowed = $event" />
                </div>
              </fieldset>
            </section>
            <section v-show="editorTab === 'solution' && !versionLoading" id="task-solution-panel" role="tabpanel" aria-labelledby="task-solution-tab" class="task-editor-section">
              <div class="task-setting-field" data-tour="task-solution">
                <h3 class="text-subtitle-2">Sample solution</h3>
                <p class="text-body-2 mb-1">The complete model that solves the task. The evaluation compares with it, and variants take their given parts and steps from it.</p>
                <v-alert v-if="solutionError" type="error" variant="tonal" density="compact">{{ solutionError }}<v-btn size="small" variant="text" @click="loadSolution">Retry</v-btn></v-alert>
                <p v-else-if="solutionXml" class="text-body-2 mb-1"><v-icon icon="mdi-check-circle-outline" color="success" size="18" class="mr-1" />{{ solutionSummary }}</p>
                <div class="d-flex flex-wrap ga-2">
                  <v-btn v-if="!readOnlyTask" :prepend-icon="selectedSolutionKeys.length ? 'mdi-pencil-outline' : 'mdi-plus'" variant="tonal" :loading="solutionLoading" :disabled="!guideLanguages.length || editorBusy || Boolean(solutionError)" @click="solutionOpen = true">{{ selectedSolutionKeys.length ? 'Edit sample solution' : 'Draw sample solution' }}</v-btn>
                </div>
                <p v-if="!guideLanguages.length && !readOnlyTask" class="text-caption text-medium-emphasis mb-0">Select a modeling language under Task first.</p>
              </div>
              <div class="task-setting-field" data-tour="task-setting-solutions">
                <span id="task-sample-solutions-label" class="task-setting-field__label">Or use your own models</span>
                <v-select v-model="selectedSolutionKeys" :items="solutionItems" aria-labelledby="task-sample-solutions-label" :readonly="readOnlyTask || saving" multiple chips :closable-chips="!readOnlyTask && !saving" density="compact" variant="outlined" hide-details />
                <v-alert v-if="unsuitableSolution" type="error" variant="tonal" density="compact" role="alert">“{{ unsuitableSolution.title }}” cannot be used: {{ unsuitableSolution.reason }}. Learners’ drawings cannot be compared with it. Remove it, or draw the solution in the language of the task.</v-alert>
                <p v-if="selectedSolutionKeys.length > 1" class="text-caption text-medium-emphasis mb-0">The first one is the basis for variants.</p>
              </div>
              <div class="task-setting-field" data-tour="task-setting-evaluation">
                <span id="task-evaluation-workflows-label" class="task-setting-field__label">Evaluation workflow</span>
                <v-select v-model="selectedEvaluationWorkflow" :items="evaluationWorkflowOptions" aria-labelledby="task-evaluation-workflows-label" :readonly="readOnlyTask || saving" density="compact" variant="outlined" :clearable="!readOnlyTask && !saving" hide-details :placeholder="selectedSolutionKeys.length ? 'Graph comparison (default)' : 'None'" persistent-placeholder>
                  <template #item="{ props: itemProps, item }"><v-list-item v-bind="itemProps" :subtitle="item.raw.description"><template #append><v-chip v-for="(value, key) in item.raw.labels" :key="String(key)" size="x-small" class="ml-1">{{ key }}={{ value }}</v-chip></template></v-list-item></template>
                </v-select>
              </div>
            </section>
            <section v-show="editorTab === 'variants' && !versionLoading" id="task-variants-panel" role="tabpanel" aria-labelledby="task-variants-tab" class="task-editor-section" data-tour="task-variants">
              <div class="tour-anchor">
                <TourBeacon tour-id="tasks-guided" class="tour-corner" />
                <TaskVariantList :variants="variants" :task-text="contentModel" :solution-xml="solutionXml" :blockers-of="blockersOf" :has-language="guideLanguages.length > 0" :readonly="readOnlyTask" :busy="editorBusy || solutionLoading" @add="addVariant" @open="openVariant($event)" @duplicate="duplicateVariant" @remove="variants = variants.filter(({ id }) => id !== $event)" />
              </div>
            </section>
            <section v-show="editorTab === 'publish' && !versionLoading" id="task-publish-panel" role="tabpanel" aria-labelledby="task-publish-tab" class="task-editor-section" data-tour="task-version">
              <div v-if="!readOnlyTask" data-tour="task-checklist">
                <h3 class="text-subtitle-2 mb-1">Ready to publish?</h3>
                <v-list density="compact" class="py-0" aria-label="Checklist for publishing">
                  <v-list-item v-for="row in checklist" :key="row.title" :title="row.title" :subtitle="row.detail" @click="editorTab = row.tab">
                    <template #prepend><v-icon :icon="row.state === 'done' ? 'mdi-check-circle' : row.state === 'open' ? 'mdi-alert-circle' : 'mdi-minus-circle-outline'" :color="row.state === 'done' ? 'success' : row.state === 'open' ? 'error' : undefined" :aria-label="row.state === 'done' ? 'Done' : row.state === 'open' ? 'Required' : 'Optional'" /></template>
                    <template #append><v-icon icon="mdi-chevron-right" size="18" /></template>
                  </v-list-item>
                </v-list>
                <v-btn class="mt-2" color="primary" variant="tonal" :disabled="!canPublish || openPoints.length > 0" @click="publishDialog = true">Publish…</v-btn>
                <p class="text-caption text-medium-emphasis mt-1 mb-0">{{ currentTask.latestReleaseId ? 'New starters get the published state everywhere, also in learning paths. You decide what begun work takes over.' : 'Learners can start this task once it is published.' }}</p>
              </div>
              <div>
                <h3 class="text-subtitle-2 mb-1">Task catalog</h3>
                <p class="text-body-2 mb-2">{{ currentTask.visibility === 'published' ? 'Learners find the complete task in the catalog once it is published.' : 'Learners do not find this task in the catalog. Learning paths can use it.' }}</p>
                <v-btn v-if="!currentTask.archivedAt" data-tour="task-visibility" variant="tonal" :loading="taskActionBusy" :disabled="saving" @click="toggleVisibility">{{ currentTask.visibility === 'published' ? 'Remove from catalog' : 'Show in catalog' }}</v-btn>
              </div>
              <h3 class="text-subtitle-2">History</h3>
              <div v-if="currentVersion" class="d-flex align-center flex-wrap ga-2">
                <span class="text-body-2">Viewing {{ versionLabel(currentVersion) }}</span>
                <v-spacer />
                <v-btn data-tour="task-branch" prepend-icon="mdi-source-branch" variant="text" :loading="taskActionBusy" :disabled="saving" @click="branchTask">Create a new task from this state</v-btn>
              </div>
              <p v-if="!versions.length" class="text-medium-emphasis mb-0">Saved and published states appear here.</p>
              <v-list v-else density="compact" aria-label="History of the task">
                <v-list-item v-for="version in versions" :key="version.id" :active="version.id === selectedVersionId" :title="versionLabel(version)" :subtitle="[ownerLabel(version.createdBy), usageLabel(version.id)].filter(Boolean).join(' · ')" @click="selectVersion(version.id)">
                  <template v-if="version.id === currentTask.latestReleaseId || version.id === currentTask.latestVersionId" #append><span class="text-caption ml-2">{{ version.id === currentTask.latestReleaseId ? 'For new starters' : 'Latest draft' }}</span></template>
                </v-list-item>
              </v-list>
            </section>
          </template>
        </div>
      </v-card>
    </div>

    <v-dialog v-model="createDialog" max-width="480" :persistent="tourRunning || creating">
      <v-card data-tour="task-create-dialog">
        <v-card-title>Create task</v-card-title>
        <v-card-text>
          <v-form @submit.prevent="createTask">
            <v-text-field v-model="newTaskName" label="Task name" autofocus :disabled="creating" :error-messages="createError" @update:model-value="createError = ''" />
            <v-autocomplete v-if="ownCollections.length" v-model="newTaskCollectionId" :items="ownCollections" item-title="name" item-value="id" label="Collection (optional)" clearable hide-details :disabled="creating" />
            <button type="submit" class="d-none" />
          </v-form>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn :disabled="creating" @click="createDialog = false">Cancel</v-btn><v-btn color="primary" :disabled="!newTaskName.trim()" :loading="creating" @click="createTask">Create</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="Boolean(collectionName)" max-width="480" :persistent="collectionBusy" @update:model-value="!$event && (collectionName = null)">
      <v-card>
        <v-card-title>{{ collectionName?.collection ? 'Rename collection' : collectionName?.source ? 'Duplicate collection' : 'New collection' }}</v-card-title>
        <v-card-text>
          <v-text-field v-model="collectionNameDraft" label="Collection name" maxlength="256" autofocus hide-details :disabled="collectionBusy" @keyup.enter="saveCollectionName" />
          <p v-if="!collectionName?.collection" class="text-caption text-medium-emphasis mt-2 mb-0">All administrators can see this collection. Only you can change it.</p>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn :disabled="collectionBusy" @click="collectionName = null">Cancel</v-btn><v-btn color="primary" :disabled="!collectionNameDraft.trim()" :loading="collectionBusy" @click="saveCollectionName">{{ collectionName?.collection ? 'Save name' : 'Create collection' }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="Boolean(collectionToDelete)" max-width="480" :persistent="collectionBusy" @update:model-value="!$event && (collectionToDelete = null)">
      <v-card>
        <v-card-title>Delete collection?</v-card-title>
        <v-card-text>“{{ collectionToDelete?.name }}” will be removed for all administrators. Its tasks are kept.</v-card-text>
        <v-card-actions><v-spacer /><v-btn :disabled="collectionBusy" @click="collectionToDelete = null">Cancel</v-btn><v-btn color="error" :loading="collectionBusy" @click="deleteCollection">Delete collection</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <TaskCollectionQuickAdd
      v-if="picker"
      :title="pickerTitle"
      search-label="Search your collections"
      :items="pickerItems"
      :read-only-items="pickerReadOnlyItems"
      :busy="membershipBusy"
      :has-changes="Object.keys(membershipDraft).length > 0"
      :error="membershipError"
      :allow-create="picker.kind === 'task'"
      @toggle="toggleMembership"
      @create="openCollectionName({ taskId: picker.kind === 'task' ? picker.task.id : undefined })"
      @save="saveMemberships"
      @close="closePicker"
    >
      <template v-if="picker.kind === 'collection'" #default>
        <TaskCatalog
          v-model="pickerSelectedTaskIds"
          :items="tasks"
          :owner-kind="ownerKind"
          :owner-label="ownerLabel"
          :assignments="collectionLoadError ? undefined : assignmentsByTask"
          :collections="collections"
          :busy="membershipBusy"
          empty-message="No active tasks available."
          selectable
        />
      </template>
    </TaskCollectionQuickAdd>

    <v-dialog :model-value="Boolean(discardDecision)" max-width="440" @update:model-value="!$event && resolveDiscard(false)">
      <v-card title="Discard unsaved changes?">
        <v-card-text>Your changes will be lost if you continue.</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="resolveDiscard(false)">Keep editing</v-btn><v-btn color="error" @click="resolveDiscard(true)">Discard changes</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <TaskSolutionEditor v-if="solutionOpen && currentTask" :task-name="currentTask.name" :content-html="contentModel" :solution-xml="solutionXml" :languages="guideLanguages" :saving="solutionSaving" @save="saveSolution" @close="solutionOpen = false" />

    <TaskVariantEditor v-if="openedVariant && currentTask" :key="openedVariant.id" ref="variantEditor" :variant="openedVariant" :solution-xml="solutionXml" :initial-part="variantStart" :languages="guideLanguages" :task-id="currentTask.id" :content="editorContent" :task-name="currentTask.name" :saving="saving" :can-save="canSaveCheckpoint" :can-publish="canPublish" @update:variant="replaceVariant" @save="saveVersion('checkpoint')" @publish="openPublish" @close="openVariantId = null" />

    <TaskPublishDialog v-if="currentTask" v-model="publishDialog" :task-id="currentTask.id" :version="{ baseVersionId: currentTask.latestVersionId, kind: 'release', ...editorContent }" :busy="saving" @confirm="saveVersion('release', $event)" />
  </v-container>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import { generateJSON } from '@tiptap/core'
import TaskRichEditor from '@/components/tasks/TaskRichEditor.vue'
import TaskCatalog, { taskCatalogOptions } from '@/components/tasks/TaskCatalog.vue'
import TaskFavoriteButton from '@/components/tasks/TaskFavoriteButton.vue'
import TaskOwnerIcon from '@/components/tasks/TaskOwnerIcon.vue'
import TaskCollectionQuickAdd from '@/components/tasks/TaskCollectionQuickAdd.vue'
import { useTaskCollections } from '@/composables/useTaskCollections'
import { taskAssignments, useTaskOwners } from '@/composables/useTaskOwners'
import TaskSolutionEditor from '@/components/tasks/TaskSolutionEditor.vue'
import TaskPublishDialog from '@/components/tasks/TaskPublishDialog.vue'
import TaskVariantEditor from '@/components/tasks/TaskVariantEditor.vue'
import TaskVariantList from '@/components/tasks/TaskVariantList.vue'
import { buildTaskConnectionOptions, buildTaskElementOptions, createTaskEditorExtensions, type TaskOptionLanguage } from '@/components/tasks/taskEditorExtensions'
import AutonomyControls from '@/components/modeling/controls/AutonomyControls.vue'
import TourBeacon from '@/components/tours/TourBeacon.vue'
import TourList from '@/components/tours/TourList.vue'
import { useTours } from '@/composables/useTours'
import { createTaskTourContext } from '@/tours/taskTourContext'
import { useTaskTours } from '@/composables/useTaskTours'
import type { AutonomyMode } from '@/model/Autonomy'
import type { DiagramLanguage } from '@/model/DiagramLanguage'
import languageService from '@/services/language/language.service'
import modelService from '@/services/model/model.service'
import taskService from '@/services/task/task.service'
import { useUserStore } from '@/stores/userStore'
import type { LanguageOverview, LanguageVersion } from '@/services/api/types/language'
import type { ModelVersionReference } from '@/services/api/types/common'
import type { TaskVariant } from '@/services/api/types/guide'
import type { PackagedLanguage } from '@/utils/modelPackage'
import { guideElements, plainText } from '@/utils/taskGuide'
import { newVariant, releaseBlockers, stepProblems, variantBlockers, variantContent } from '@/utils/taskVariants'
import type { ModelVersionInfo, WorkspaceLanguageReference } from '@/services/api/types/model'
import type { Task, TaskCollection, TaskRollout, TaskUsage, TaskVersion, TaskVersionInfo, TaskVersionKind } from '@/services/api/types/task'
import { notifyError, notifySuccess } from '@/composables/useNotifications'
import evaluationService from '@/services/evaluation/evaluation.service'
import type { EvaluationWorkflow } from '@/services/api/types/evaluation'
import { linkOf } from '@/collab/storage/workpiece'
import { releaseVersionLabel } from '@/utils/versions'

const tasks = ref<Task[]>([])
const archivedTasks = ref<Task[]>([])
const loadingLists = ref({ active: true, archive: false })
const taskListErrors = ref({ active: false, archive: false })
const currentTask = ref<Task | null>(null)
const currentVersion = ref<TaskVersion | null>(null)
const latestVersion = shallowRef<TaskVersion | null>(null)
const latestRelease = ref<TaskVersion | null>(null)
const comparisonsLoaded = ref(false)
const versionLoading = ref(false)
const versions = ref<TaskVersionInfo[]>([])
const languages = ref<LanguageOverview[]>([])
const availableLanguageOptions = ref<{ title: string; value: string }[]>([])
const loadedLanguages = ref<Record<string, LanguageVersion<DiagramLanguage>>>({})
/** `languages`: the language versions the model was drawn in. */
const solutionOptions = ref<{ title: string; value: string; languages: string[] }[]>([])
const languageLabels = ref<Record<string, string>>({})
const catalogOptions = ref(taskCatalogOptions())
const view = ref('all')
const route = useRoute()
const router = useRouter()
const routeTaskError = ref('')
const returnTaskId = ref<string | null>(null)
const panelHeading = ref<HTMLElement | null>(null)
const panelBody = ref<HTMLElement | null>(null)
const richEditor = ref<InstanceType<typeof TaskRichEditor> | null>(null)
const editorTab = ref<'task' | 'solution' | 'variants' | 'publish'>('task')

const saving = ref(false)
const taskActionBusy = ref(false)
const taskError = ref('')
const nameError = ref('')
const titleModel = ref('')
const contentModel = ref('')
const autonomyMode = ref<AutonomyMode>('free')
const connectionPreviewAllowed = ref(false)
const selectedLanguageKeys = ref<string[]>([])
const selectedSolutionKeys = ref<string[]>([])
const selectedEvaluationWorkflow = ref<string | null>(null)
const variants = shallowRef<TaskVariant[]>([])
const openVariantId = ref<string | null>(null)
const openedVariant = computed(() => variants.value.find(({ id }) => id === openVariantId.value) ?? null)
const variantStart = ref<string>()
const openVariant = (id: string, part?: string) => {
  if (part && openVariantId.value === id) variantEditor.value?.select(part)
  variantStart.value = part
  openVariantId.value = id
}
const replaceVariant = (variant: TaskVariant) => {
  variants.value = variants.value.map((row) => (row.id === variant.id ? variant : row))
}
const nameOfCopy = (name: string) => {
  const taken = new Set(variants.value.map((row) => row.name))
  let copy = name
  for (let number = 2; taken.has(copy); number++) copy = `${name} ${number}`
  return copy
}
const addVariant = () => {
  const variant = newVariant()
  variants.value = [...variants.value, { ...variant, name: nameOfCopy(variant.name) }]
  openVariant(variant.id, '@about')
}
const duplicateVariant = (id: string) => {
  const at = variants.value.findIndex((row) => row.id === id)
  const source = variants.value[at]
  const steps = source.steps.map((step) => ({ ...step, id: globalThis.crypto.randomUUID() }))
  variants.value = [...variants.value.slice(0, at + 1), { ...source, id: globalThis.crypto.randomUUID(), name: nameOfCopy(source.name), steps }, ...variants.value.slice(at + 1)]
}
const evaluationWorkflows = ref<EvaluationWorkflow[]>([])
const selectedVersionId = ref<string | null>(null)
const createDialog = ref(false)
const newTaskName = ref('')
const newTaskCollectionId = ref<string | null>(null)
const createError = ref('')
const creating = ref(false)
const publishDialog = ref(false)
const userStore = useUserStore()

const versionReferenceKey = (entityId: string, versionId: string) => `${entityId}:${versionId}`
const solutionLanguages = (version: Pick<ModelVersionInfo, 'workspaceLanguages'>) => version.workspaceLanguages.map(({ languageId, versionId }) => versionReferenceKey(languageId, versionId))
const parseReferenceKey = (value: string) => {
  const separator = value.indexOf(':')
  return { entityId: value.slice(0, separator), versionId: value.slice(separator + 1) }
}
const languageOptions = computed(() => availableLanguageOptions.value)
const evaluationWorkflowOptions = computed(() => evaluationWorkflows.value.map((workflow) => ({ title: workflow.name, value: workflow.name, description: workflow.description ?? 'No description', labels: workflow.labels })))
const selectedTaskLanguages = computed<TaskOptionLanguage[]>(() =>
  selectedLanguageKeys.value.flatMap((key) => {
    const version = loadedLanguages.value[key]
    if (!version) return []
    const { entityId: languageId } = parseReferenceKey(key)
    const languageName = languages.value.find((item) => item.id === languageId)?.name ?? languageId
    return [
      {
        id: languageId,
        name: languageName,
        elements: version.data.elements,
        connections: version.data.connections
      }
    ]
  })
)
const guideLanguages = computed<PackagedLanguage[]>(() =>
  selectedLanguageKeys.value.flatMap((key) => {
    const version = loadedLanguages.value[key]
    if (!version) return []
    const { entityId: languageId, versionId } = parseReferenceKey(key)
    return [{ languageId, versionId, name: languages.value.find((item) => item.id === languageId)?.name ?? languageId, data: version.data, includedLanguageVersions: version.includedLanguageVersions }]
  })
)
const elementOptions = computed(() => buildTaskElementOptions(selectedTaskLanguages.value))
const connectionOptions = computed(() => buildTaskConnectionOptions(selectedTaskLanguages.value))
const formatDate = (date: string) => new Date(date).toLocaleDateString(undefined, { dateStyle: 'medium' })
const formatTime = (date: string) => new Date(date).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const taskStatus = (task: Task) => {
  if (task.archivedAt) return `Archived ${formatDate(task.archivedAt)}`
  return [
    !task.latestReleaseId ? 'Draft' : task.latestVersionId === task.latestReleaseId ? 'Published' : 'Published · Unpublished changes',
    task.visibility === 'published' ? 'In the catalog' : 'Not in the catalog'
  ].join(' · ')
}

const { collections, favorites, loadError: collectionLoadError, load: loadCollections, toggleFavorite, setMemberships, create: createCollection, reorder: reorderCollection, rename: renameCollection, remove: removeCollection } = useTaskCollections()
const { ownerKind, ownerLabel } = useTaskOwners(() => [...tasks.value, ...archivedTasks.value, ...collections.value])
const ownCollections = computed(() => collections.value.filter((collection) => ownerKind(collection) === 'mine'))
const isFavoriteCollection = (id: string) => favorites.value.collectionIds.includes(id)
const sidebarCollections = computed(() => collections.value.filter((collection) => ownerKind(collection) === 'mine' || isFavoriteCollection(collection.id)))
const selectedCollection = computed(() => collections.value.find((collection) => collection.id === view.value) ?? null)
const editableCollection = computed(() => selectedCollection.value && ownerKind(selectedCollection.value) === 'mine' ? selectedCollection.value : null)
const viewTitle = computed(() => selectedCollection.value?.name ?? ({ all: 'All Tasks', favorites: 'Favorites', collections: 'All collections', archive: 'Archive' }[view.value] ?? 'Collection'))
const searchLabel = computed(() => {
  if (view.value === 'favorites') return 'Search favorites'
  if (view.value === 'archive') return 'Search archive'
  return selectedCollection.value ? 'Search in collection' : 'Search tasks'
})
const searchTerm = computed(() => catalogOptions.value.query.trim().toLocaleLowerCase())
const matchesSearch = (name: string) => name.toLocaleLowerCase().includes(searchTerm.value)
const visibleCollections = computed(() => {
  if (view.value === 'favorites') return collections.value.filter(({ id, name }) => isFavoriteCollection(id) && matchesSearch(name))
  return []
})
const assignmentsByTask = computed(() => taskAssignments(collections.value, ownerKind))
const activeTasksById = computed(() => new Map(tasks.value.map((task) => [task.id, task])))
const collectionTasks = computed(() => (selectedCollection.value?.taskIds ?? []).flatMap((id) => activeTasksById.value.get(id) ?? []))
const catalogTasks = computed(() => {
  if (selectedCollection.value) return collectionTasks.value
  if (view.value === 'archive') return archivedTasks.value
  if (view.value === 'favorites') return tasks.value.filter(({ id }) => favorites.value.taskIds.includes(id))
  return tasks.value
})
const listError = computed(() => {
  if (routeTaskError.value) return routeTaskError.value
  if (collectionLoadError.value && (view.value === 'collections' || view.value === 'favorites' || selectedCollection.value)) return 'Collections could not be loaded.'
  if (view.value !== 'collections' && taskListErrors.value[view.value === 'archive' ? 'archive' : 'active']) return 'Tasks could not be loaded.'
  if (!selectedCollection.value && !['all', 'favorites', 'collections', 'archive'].includes(view.value)) return 'This collection is no longer available.'
  return ''
})
const loading = computed(() => loadingLists.value[view.value === 'archive' ? 'archive' : 'active'])
const emptyMessage = computed(() => {
  if (view.value === 'favorites') return visibleCollections.value.length ? 'No favorite tasks.' : 'No favorites yet. Use a star to add one.'
  if (view.value === 'archive') return 'No archived tasks.'
  if (selectedCollection.value) return 'No active tasks in this collection.'
  return 'No tasks yet.'
})

const reorderBusy = ref(false)
const saveOrder = async (ids: string[]) => {
  const collection = editableCollection.value
  if (!collection || reorderBusy.value || ids.length < 2) return
  const reorderedIds = new Set(ids)
  const activeIds = new Set(collectionTasks.value.map(({ id }) => id))
  if (reorderedIds.size !== ids.length || !ids.every((id) => activeIds.has(id))) {
    notifyError('The tasks in this collection changed. Try moving the task again.')
    return
  }
  let index = 0
  // Keep archived and filtered-out tasks in their original slots.
  const order = collection.taskIds.map((id) => reorderedIds.has(id) ? ids[index++] : id)
  reorderBusy.value = true
  try {
    await reorderCollection(collection, order)
  } finally {
    reorderBusy.value = false
  }
}

const collectionName = ref<{ collection?: TaskCollection; source?: TaskCollection; taskId?: string } | null>(null)
const collectionNameDraft = ref('')
const collectionBusy = ref(false)
const collectionToDelete = ref<TaskCollection | null>(null)
const openCollectionName = (target: { collection?: TaskCollection; source?: TaskCollection; taskId?: string } = {}) => {
  collectionNameDraft.value = target.collection?.name ?? (target.source ? `${target.source.name} – Copy`.slice(0, 256) : '')
  collectionName.value = target
}
const saveCollectionName = async () => {
  const target = collectionName.value
  const name = collectionNameDraft.value.trim()
  if (!target || !name || collectionBusy.value) return
  if (!target.taskId && !(await confirmLeaving())) return
  collectionBusy.value = true
  try {
    if (target.collection) {
      if (await renameCollection(target.collection.id, name)) collectionName.value = null
      return
    }
    const createdId = await createCollection(name, target.source?.taskIds ?? (target.taskId ? [target.taskId] : []))
    if (!createdId) return
    collectionName.value = null
    if (target.taskId) {
      notifySuccess(`Added to “${name}”.`)
    } else {
      await navigateAfterMutation(listPath(createdId))
    }
  } finally {
    collectionBusy.value = false
  }
}
const deleteCollection = async () => {
  const target = collectionToDelete.value
  if (!target || collectionBusy.value) return
  collectionBusy.value = true
  try {
    if (await removeCollection(target.id)) {
      collectionToDelete.value = null
      await navigateAfterMutation(listPath('collections'), true)
    }
  } finally {
    collectionBusy.value = false
  }
}

const picker = ref<{ kind: 'task'; task: Task } | { kind: 'collection'; collection: TaskCollection } | null>(null)
const membershipDraft = ref<Record<string, boolean>>({})
const membershipBusy = ref(false)
const membershipError = ref('')
const pickerTitle = computed(() => {
  const target = picker.value
  return target?.kind === 'task' ? `Collections for “${target.task.name}”` : target ? `Add tasks to “${target.collection.name}”` : ''
})
const pickerItems = computed(() => {
  const target = picker.value
  if (target?.kind !== 'task') return []
  return ownCollections.value.map((collection) => ({
    id: collection.id,
    title: collection.name,
    selected: membershipDraft.value[collection.id] ?? collection.taskIds.includes(target.task.id)
  }))
})
const pickerCollectionTaskIds = computed(() => {
  const target = picker.value
  if (target?.kind !== 'collection') return new Set<string>()
  return new Set(collections.value.find(({ id }) => id === target.collection.id)?.taskIds ?? [])
})
const pickerSelectedTaskIds = computed({
  get: () => tasks.value
    .filter(({ id }) => membershipDraft.value[id] ?? pickerCollectionTaskIds.value.has(id))
    .map(({ id }) => id),
  set: (ids: string[]) => {
    const before = new Set(pickerSelectedTaskIds.value)
    const after = new Set(ids)
    const assigned = pickerCollectionTaskIds.value
    for (const id of new Set([...before, ...after])) {
      if (before.has(id) === after.has(id)) continue
      if (assigned.has(id) === after.has(id)) delete membershipDraft.value[id]
      else membershipDraft.value[id] = after.has(id)
    }
  }
})
const pickerReadOnlyItems = computed(() => {
  const target = picker.value
  if (target?.kind !== 'task') return []
  return collections.value.filter((collection) => ownerKind(collection) !== 'mine' && collection.taskIds.includes(target.task.id))
    .map((collection) => ({ id: collection.id, title: collection.name, subtitle: ownerLabel(collection.ownerId) }))
})
const openCollectionPicker = (task: Task) => {
  membershipError.value = ''
  membershipDraft.value = {}
  picker.value = { kind: 'task', task }
  if (collectionLoadError.value) {
    membershipError.value = 'Collections could not be loaded.'
    void loadCollections().then(() => {
      if (picker.value?.kind === 'task' && picker.value.task.id === task.id && !collectionLoadError.value) membershipError.value = ''
    })
  }
}
const openTaskPicker = (collection: TaskCollection) => {
  membershipError.value = ''
  membershipDraft.value = {}
  picker.value = { kind: 'collection', collection }
}
const closePicker = () => {
  if (!membershipBusy.value) picker.value = null
}
const toggleMembership = (id: string) => {
  const item = pickerItems.value.find((entry) => entry.id === id)
  if (!item) return
  if (id in membershipDraft.value) delete membershipDraft.value[id]
  else membershipDraft.value[id] = !item.selected
}
const saveMemberships = async () => {
  const target = picker.value
  if (!target || membershipBusy.value) return
  membershipBusy.value = true
  membershipError.value = ''
  try {
    const changes = Object.entries(membershipDraft.value).map(([id, included]) => target.kind === 'task'
      ? { collectionId: id, taskId: target.task.id, included }
      : { collectionId: target.collection.id, taskId: id, included })
    const failed = await setMemberships(changes)
    membershipDraft.value = Object.fromEntries(failed.map((change) => [target.kind === 'task' ? change.collectionId : change.taskId, change.included]))
    if (failed.length) {
      membershipError.value = 'Some changes could not be saved. Try again.'
    } else {
      picker.value = null
      notifySuccess('Collection assignments saved.')
    }
  } finally {
    membershipBusy.value = false
  }
}

const versionLabel = (version: TaskVersionInfo) => `${version.kind === 'release' ? 'Published' : 'Saved'} ${formatTime(version.createdAt)}${version.releaseName ? ` · ${version.releaseName}` : ''}`
const workspaceLanguages = (): WorkspaceLanguageReference[] =>
  selectedLanguageKeys.value.map((key) => {
    const { entityId: languageId, versionId } = parseReferenceKey(key)
    return { languageId, versionId, source: 'required' }
  })
const sampleSolutions = (): ModelVersionReference[] =>
  selectedSolutionKeys.value.map((key) => {
    const { entityId: modelId, versionId } = parseReferenceKey(key)
    return { modelId, versionId }
  })

const contentExtensions = createTaskEditorExtensions()
const versionContent = (version: Pick<TaskVersion, 'data' | 'workspaceLanguages'>) => JSON.stringify([
  generateJSON(version.data.contentHtml, contentExtensions),
  version.data.autonomyMode,
  version.data.connectionPreviewAllowed ?? false,
  version.workspaceLanguages.map((reference) => [reference.languageId, reference.versionId, reference.source]),
  version.data.sampleSolutions.map((reference) => [reference.modelId, reference.versionId]),
  version.data.evaluationWorkflows ?? [],
  (version.data.variants ?? []).map(variantContent)
])
const editorContent = computed(() => ({
  workspaceLanguages: workspaceLanguages(),
  data: { contentHtml: contentModel.value, autonomyMode: autonomyMode.value, connectionPreviewAllowed: connectionPreviewAllowed.value, sampleSolutions: sampleSolutions(), evaluationWorkflows: selectedEvaluationWorkflow.value ? [selectedEvaluationWorkflow.value] : [], variants: variants.value }
}))
const editorState = computed(() => versionContent(editorContent.value))
const loadedState = ref('')
const releaseState = computed(() => latestRelease.value ? versionContent(latestRelease.value) : null)
const historicalVersion = computed(() => Boolean(currentVersion.value && currentVersion.value.id !== currentTask.value?.latestVersionId))
const readOnlyTask = computed(() => Boolean(currentTask.value?.archivedAt) || historicalVersion.value)
const editorBusy = computed(() => versionLoading.value || saving.value)
const contentDirty = computed(() => comparisonsLoaded.value && editorState.value !== loadedState.value)
const nameDirty = computed(() => Boolean(currentTask.value && titleModel.value.trim() !== currentTask.value.name))
const editorDirty = computed(() => !readOnlyTask.value && (contentDirty.value || nameDirty.value))
const canSaveVersion = computed(() => Boolean(currentTask.value) && comparisonsLoaded.value && !editorBusy.value && !taskActionBusy.value && !readOnlyTask.value && Boolean(titleModel.value.trim()))
const canSaveCheckpoint = computed(() => canSaveVersion.value && editorDirty.value)
const canPublish = computed(() => canSaveVersion.value && editorState.value !== releaseState.value)

// The first sample solution is the complete solution that variants are derived from.
const solutionXml = ref<string | null>(null)
const solutionLoading = ref(false)
const solutionError = ref('')
const solutionOpen = ref(false)
const solutionSaving = ref(false)
let solutionRequest = 0
let savedSolution: { key: string; xml: string } | null = null
const foreignSolutionLanguages = ref<Record<string, string[]>>({})
const loadSolution = async () => {
  const [key] = selectedSolutionKeys.value
  const request = ++solutionRequest
  solutionError.value = ''
  solutionXml.value = key && savedSolution?.key === key ? savedSolution.xml : null
  solutionLoading.value = Boolean(key) && !solutionXml.value
  if (!solutionLoading.value) return
  const { entityId: modelId, versionId } = parseReferenceKey(key)
  const version = currentVersion.value
  try {
    // Saved references may belong to another author; new ones are own models that no task version names yet.
    const referenced = version?.data.sampleSolutions.some((row) => row.modelId === modelId && row.versionId === versionId)
    const { data } = version && referenced
      ? await taskService.getSampleSolution(version.taskId, version.id, modelId, versionId)
      : await modelService.getVersion((await modelService.get(modelId)).data, versionId)
    foreignSolutionLanguages.value[key] = solutionLanguages(data)
    if (request === solutionRequest) solutionXml.value = String(data.data.xml ?? '')
  } catch {
    if (request === solutionRequest) solutionError.value = 'The sample solution could not be loaded.'
  } finally {
    if (request === solutionRequest) solutionLoading.value = false
  }
}
watch(() => selectedSolutionKeys.value[0], loadSolution)
const solutionSummary = computed(() => {
  const parts = [...guideElements(solutionXml.value ?? '').values()]
  const connections = parts.filter((part) => part.connection).length
  const count = (amount: number, noun: string) => `${amount} ${noun}${amount === 1 ? '' : 's'}`
  return `${count(parts.length - connections, 'element')}, ${count(connections, 'connection')}`
})
const languageLabel = (key: string) => languageLabels.value[key] ?? 'another language version'
/** Why a model cannot be the sample solution; the server refuses it when publishing. */
const solutionMismatch = (used: string[]) => {
  const other = used.find((key) => !selectedLanguageKeys.value.includes(key))
  return other && selectedLanguageKeys.value.length ? `${languageLabel(other)}, this task uses ${selectedLanguageKeys.value.map(languageLabel).join(' and ')}` : null
}
const solutionItems = computed(() => {
  const known = new Set(solutionOptions.value.map(({ value }) => value))
  const foreign = selectedSolutionKeys.value.filter((key) => !known.has(key)).map((value) => ({ title: 'Solution of another author', value, languages: foreignSolutionLanguages.value[value] ?? [] }))
  return [...solutionOptions.value, ...foreign].map(({ title, value, languages: used }) => {
    const reason = solutionMismatch(used)
    // A selected one must stay removable.
    return { title, value, reason, props: { subtitle: reason ?? undefined, disabled: Boolean(reason) && !selectedSolutionKeys.value.includes(value) } }
  })
})
const unsuitableSolution = computed(() => solutionItems.value.find(({ value, reason }) => reason && selectedSolutionKeys.value.includes(value)))
/** Continues the author's own solution model. Someone else's model, or one with newer work in it, stays untouched. */
const ownSolutionModel = async (name: string) => {
  const [key] = selectedSolutionKeys.value
  if (key) {
    const { entityId: modelId, versionId } = parseReferenceKey(key)
    const model = await modelService.get(modelId).then(({ data }) => data, () => null)
    if (model && !model.archivedAt && !model.taskVersion && !linkOf(model.preferences) && model.latestVersionId === versionId) return model
  }
  return (await modelService.create({ name })).data
}
const saveSolution = async (xml: string) => {
  const task = currentTask.value
  if (!task || solutionSaving.value) return
  if (!guideElements(xml).size) {
    notifyError('The sample solution is empty.')
    return
  }
  solutionSaving.value = true
  try {
    const model = await ownSolutionModel(`${task.name} – Sample solution`.slice(0, 256))
    const { data: version } = await modelService.createVersion(model, { baseVersionId: model.latestVersionId, workspaceLanguages: workspaceLanguages(), data: { format: 'maxgraph-xml', version: 1, xml, name: model.name }, kind: 'release', releaseName: 'Sample solution' })
    const key = versionReferenceKey(model.id, version.id)
    savedSolution = { key, xml }
    solutionOptions.value = [{ title: `${model.name} · ${releaseVersionLabel(version)}`, value: key, languages: solutionLanguages(version) }, ...solutionOptions.value]
    selectedSolutionKeys.value = [key, ...selectedSolutionKeys.value.slice(1)]
    solutionOpen.value = false
    notifySuccess('Sample solution ready. Save the task to keep it.')
  } catch (caught) {
    notifyError((caught as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The sample solution could not be saved.')
  } finally {
    solutionSaving.value = false
  }
}

// What publishing still needs; the server checks the same.
const blockersOf = (variant: TaskVariant) => {
  // Without the solution at hand, only the server can compare with it.
  if (selectedSolutionKeys.value.length && !solutionXml.value) return variantBlockers(variant)
  return releaseBlockers(variant, solutionXml.value)
}
const checklist = computed(() => {
  const required = variants.value.length > 0
  const state = (done: boolean, needed = required) => (done ? ('done' as const) : needed ? ('open' as const) : ('optional' as const))
  const text = Boolean(plainText(contentModel.value))
  const solved = selectedSolutionKeys.value.length > 0
  // Guided tasks from before the variants may be published again without a solution.
  const inherited = Boolean(latestRelease.value?.data.variants?.length && !latestRelease.value.data.sampleSolutions.length)
  return [
    { title: 'Modeling language', detail: selectedLanguageKeys.value.length ? 'Selected' : 'Learners choose one themselves', state: state(selectedLanguageKeys.value.length > 0), tab: 'task' as const },
    { title: 'Complete task text', detail: text ? 'Written' : 'Missing', state: state(text), tab: 'task' as const },
    { title: 'Complete sample solution', detail: unsuitableSolution.value ? `Unsuitable: ${unsuitableSolution.value.reason}` : solved ? 'Available' : required && !inherited ? 'Variants need it' : 'Without it there is no automatic evaluation', state: unsuitableSolution.value ? ('open' as const) : state(solved, required && !inherited), tab: 'solution' as const },
    ...variants.value.map((variant) => {
      const blockers = blockersOf(variant)
      return { title: `Variant “${variant.name}”`, detail: blockers[0] ?? 'Ready', state: state(!blockers.length), tab: 'variants' as const }
    })
  ]
})
const openPoints = computed(() => checklist.value.filter((row) => row.state === 'open'))
const openPublish = () => {
  const [point] = openPoints.value
  if (!point) {
    publishDialog.value = true
    return
  }
  if (!openedVariant.value) editorTab.value = 'publish'
  notifyError(`${point.title}: ${point.detail}`)
}

const listRequests = { active: 0, archive: 0 }
const loadTasks = async (archived = view.value === 'archive') => {
  const scope = archived ? 'archive' : 'active'
  const request = ++listRequests[scope]
  loadingLists.value[scope] = true
  taskListErrors.value[scope] = false
  try {
    const items = await taskService.listAll({ archived })
    if (request === listRequests[scope]) (archived ? archivedTasks : tasks).value = items
  } catch {
    if (request === listRequests[scope]) taskListErrors.value[scope] = true
  } finally {
    if (request === listRequests[scope]) loadingLists.value[scope] = false
  }
}
const retryList = () => {
  if (routeTaskId()) {
    void syncRoute()
    return
  }
  void loadCollections()
  if (view.value !== 'collections') void loadTasks()
}
const updateListTask = (task: Task) => {
  const target = task.archivedAt ? archivedTasks : tasks
  const other = task.archivedAt ? tasks : archivedTasks
  other.value = other.value.filter(({ id }) => id !== task.id)
  const index = target.value.findIndex(({ id }) => id === task.id)
  if (index < 0) target.value.push(task)
  else target.value[index] = task
}

const focusPanel = async () => {
  await nextTick()
  panelBody.value?.scrollTo({ top: 0 })
  panelHeading.value?.focus()
}
const discardDecision = shallowRef<((discard: boolean) => void) | null>(null)
const resolveDiscard = (discard: boolean) => {
  const decision = discardDecision.value
  discardDecision.value = null
  decision?.(discard)
}
const confirmLeaving = () => {
  if (saving.value || taskActionBusy.value || creating.value || reorderBusy.value || collectionBusy.value || membershipBusy.value || discardDecision.value) return Promise.resolve(false)
  if (!editorDirty.value) return Promise.resolve(true)
  return new Promise<boolean>((resolve) => { discardDecision.value = resolve })
}
onBeforeRouteLeave(confirmLeaving)

let taskRequest = 0
const closeTask = () => {
  taskRequest += 1
  currentTask.value = null
  comparisonsLoaded.value = false
  versionLoading.value = false
}
const listPath = (destination: string) => {
  if (destination === 'all') return '/tasks'
  if (['collections', 'favorites', 'archive'].includes(destination)) return `/tasks/${destination}`
  return `/tasks/collections/${encodeURIComponent(destination)}`
}
const taskLocation = (task: Task, destination: string): RouteLocationRaw => ({
  path: `/tasks/${encodeURIComponent(task.id)}`,
  query: destination === 'all' ? {} : { from: destination }
})
const listViewport = () => panelBody.value?.querySelector<HTMLElement>('.v-table__wrapper')
const listStates = new Map<string, { options: typeof catalogOptions.value; top: number; left: number }>()
let authorizedDestination: string | null = null
let focusNewTask: string | null = null
let routeRequest = 0

const rememberList = () => {
  if (currentTask.value || routeTaskId()) return
  const viewport = listViewport()
  if (viewport) listStates.set(view.value, { options: catalogOptions.value, top: viewport.scrollTop, left: viewport.scrollLeft })
}
const navigateAfterMutation = async (location: RouteLocationRaw, replace = false) => {
  const destination = router.resolve(location).fullPath
  authorizedDestination = destination
  try {
    await (replace ? router.replace(location) : router.push(location))
  } finally {
    if (authorizedDestination === destination) authorizedDestination = null
  }
}
onBeforeRouteUpdate(async (to) => {
  if (authorizedDestination !== to.fullPath && !(await confirmLeaving())) return false
  rememberList()
})

const routeTaskId = () => !route.params.section && typeof route.params.entryId === 'string' ? route.params.entryId : null
const syncRoute = async () => {
  if (route.name !== 'Tasks') return
  const request = ++routeRequest
  const taskId = routeTaskId()
  const previousTask = currentTask.value?.id ?? null
  const section = route.params.section
  const source = route.query.from
  // vue-router reports a missing optional param as an empty string.
  let destination = section === 'collections' && typeof route.params.entryId === 'string' && route.params.entryId
    ? route.params.entryId
    : typeof section === 'string' && section ? section : 'all'
  routeTaskError.value = ''
  openVariantId.value = null
  solutionOpen.value = false
  closeTask()

  if (taskId) {
    try {
      const knownTask = tasks.value.find(({ id }) => id === taskId) ?? archivedTasks.value.find(({ id }) => id === taskId)
      const task = knownTask ?? (await taskService.get(taskId)).data
      if (request !== routeRequest) return
      if (typeof source === 'string' && (/^[0-9a-f-]{36}$/i.test(source) || ['favorites', 'archive'].includes(source))) destination = source
      else if (task.archivedAt) destination = 'archive'
      view.value = destination
      const focusContent = focusNewTask === taskId
      focusNewTask = null
      await openTask(task, focusContent)
    } catch {
      if (request === routeRequest) routeTaskError.value = 'This task could not be opened.'
    }
    return
  }

  view.value = destination
  returnTaskId.value = previousTask
  const state = listStates.get(destination)
  const sort = destination === 'archive' ? 'newest' : selectedCollection.value ? 'collection' : 'name'
  catalogOptions.value = state?.options ?? { ...taskCatalogOptions(sort), columnWidths: catalogOptions.value.columnWidths }
  if (destination === 'archive' && (!listRequests.archive || taskListErrors.value.archive)) await loadTasks()
  if (request !== routeRequest) return
  await nextTick()
  if (request !== routeRequest) return
  const row = previousTask && panelBody.value?.querySelector<HTMLElement>(`[data-task-row="${CSS.escape(previousTask)}"]`)
  const focusTarget = row || panelHeading.value
  focusTarget?.focus({ preventScroll: true })
  listViewport()?.scrollTo({ top: state?.top ?? 0, left: state?.left ?? 0 })
}
const navigate = (destination: string) => router.push(listPath(destination))
const navigateToTask = (task: Task) => router.push(taskLocation(task, view.value))
const backToList = () => {
  const path = listPath(view.value)
  if (router.options.history.state.back === path) router.back()
  else void router.replace(path)
}

const applyVersion = (version: TaskVersion | null) => {
  currentVersion.value = version
  selectedVersionId.value = version?.id ?? null
  contentModel.value = version?.data.contentHtml ?? '<p></p>'
  autonomyMode.value = version?.data.autonomyMode ?? 'free'
  connectionPreviewAllowed.value = version?.data.connectionPreviewAllowed ?? false
  selectedLanguageKeys.value = version?.workspaceLanguages.map((item) => versionReferenceKey(item.languageId, item.versionId)) ?? []
  selectedSolutionKeys.value = version?.data.sampleSolutions.map((item) => versionReferenceKey(item.modelId, item.versionId)) ?? []
  selectedEvaluationWorkflow.value = version?.data.evaluationWorkflows?.[0] ?? null
  variants.value = version?.data.variants ?? []
  loadedState.value = editorState.value
}
const loadSelectedLanguages = async () => {
  const results = await Promise.allSettled(
    selectedLanguageKeys.value.filter((key) => !loadedLanguages.value[key]).map(async (key) => {
      const { entityId: languageId, versionId } = parseReferenceKey(key)
      loadedLanguages.value[key] = (await languageService.getVersion<DiagramLanguage>(languageId, versionId)).data
    })
  )
  if (results.some((result) => result.status === 'rejected')) notifyError('Some workspace languages could not be loaded.')
}
const usage = ref<TaskUsage[]>([])
const loadUsage = async (taskId: string) => {
  // Only information next to the history; without it the editor works all the same.
  const { data } = await taskService.usage(taskId).catch(() => ({ data: [] as TaskUsage[] }))
  if (currentTask.value?.id === taskId) usage.value = data
}
const usageLabel = (versionId: string) => {
  const row = usage.value.find((entry) => entry.versionId === versionId)
  return row ? `${row.models} begun ${row.models === 1 ? 'model' : 'models'}${row.updated ? `, ${row.updated} of them with a later text or evaluation` : ''}` : ''
}
const fetchVersions = async (taskId: string) => {
  const entries: TaskVersionInfo[] = []
  let total = 0
  do {
    const page = (await taskService.listVersions(taskId, entries.length, 100)).data
    entries.push(...page.items)
    total = page.items.length ? page.total : 0
  } while (entries.length < total)
  return entries
}
const openTask = async (task: Task, focusContent = false) => {
  const request = ++taskRequest
  currentTask.value = task
  titleModel.value = task.name
  editorTab.value = 'task'
  taskError.value = ''
  nameError.value = ''
  comparisonsLoaded.value = false
  versionLoading.value = true
  versions.value = []
  usage.value = []
  void loadUsage(task.id)
  latestVersion.value = null
  latestRelease.value = null
  applyVersion(null)
  if (!focusContent) focusPanel()
  try {
    const [entries, latest, release] = await Promise.all([
      task.latestVersionId ? fetchVersions(task.id) : Promise.resolve([]),
      task.latestVersionId ? taskService.getVersion(task.id, task.latestVersionId).then(({ data }) => data) : Promise.resolve(null),
      task.latestReleaseId && task.latestReleaseId !== task.latestVersionId
        ? taskService.getVersion(task.id, task.latestReleaseId).then(({ data }) => data)
        : Promise.resolve(null)
    ])
    if (request !== taskRequest) return
    versions.value = entries
    latestVersion.value = latest
    latestRelease.value = release ?? (latest?.kind === 'release' ? latest : null)
    applyVersion(latest)
    await loadSelectedLanguages()
    if (request === taskRequest) comparisonsLoaded.value = true
  } catch {
    if (request === taskRequest) taskError.value = 'The task versions could not be loaded.'
  } finally {
    if (request === taskRequest) versionLoading.value = false
  }
  if (focusContent && request === taskRequest) {
    await nextTick()
    if (taskError.value) focusPanel()
    else richEditor.value?.focus()
  }
}
const retryTask = () => {
  if (currentTask.value) void openTask(currentTask.value)
}
const useVersionAsDraft = () => {
  const latest = latestVersion.value
  if (!latest || !historicalVersion.value || currentTask.value?.archivedAt || versionLoading.value) return
  currentVersion.value = latest
  selectedVersionId.value = latest.id
  loadedState.value = versionContent(latest)
  editorTab.value = 'task'
  focusPanel()
}
const selectVersion = async (id: string | null) => {
  const task = currentTask.value
  if (!task || !id || id === selectedVersionId.value || versionLoading.value || !(await confirmLeaving())) return
  const request = ++taskRequest
  versionLoading.value = true
  try {
    const { data } = await taskService.getVersion(task.id, id)
    if (request !== taskRequest) return
    titleModel.value = task.name
    nameError.value = ''
    applyVersion(data)
    await loadSelectedLanguages()
    if (request === taskRequest) {
      editorTab.value = 'task'
      focusPanel()
    }
  } catch {
    if (request === taskRequest) notifyError('This version could not be loaded. Try again.')
  } finally {
    if (request === taskRequest) versionLoading.value = false
  }
}

const openCreate = () => {
  newTaskName.value = ''
  newTaskCollectionId.value = editableCollection.value?.id ?? null
  createError.value = ''
  createDialog.value = true
}
const createTask = async () => {
  const name = newTaskName.value.trim()
  const collectionId = newTaskCollectionId.value
  if (!name || creating.value || !(await confirmLeaving())) return
  creating.value = true
  createError.value = ''
  try {
    const { data: task } = await taskService.create({ name })
    updateListTask(task)
    createDialog.value = false
    const failed = collectionId ? await setMemberships([{ collectionId, taskId: task.id, included: true }]) : []
    focusNewTask = task.id
    await navigateAfterMutation(taskLocation(task, collectionId && !failed.length ? collectionId : 'all'))
    if (failed.length) {
      openCollectionPicker(task)
      membershipDraft.value = Object.fromEntries(failed.map((change) => [change.collectionId, change.included]))
      membershipError.value = 'The task was created. Its collection assignment could not be saved.'
    }
  } catch {
    createError.value = 'The task could not be created. Try again.'
  } finally {
    creating.value = false
  }
}
const updateCurrentTask = (task: Task) => {
  currentTask.value = task
  updateListTask(task)
}
const toggleVisibility = async () => {
  const task = currentTask.value
  if (!task || taskActionBusy.value || saving.value) return
  taskActionBusy.value = true
  try {
    const { data } = await taskService.update(task.id, { visibility: task.visibility === 'published' ? 'private' : 'published' })
    updateCurrentTask({ ...task, visibility: data.visibility })
    notifySuccess(data.visibility === 'published' ? 'Learners now find the task in the catalog.' : 'Task removed from the catalog.')
  } catch {
    notifyError('The task visibility could not be saved.')
  } finally {
    taskActionBusy.value = false
  }
}
const saveVersion = async (kind: TaskVersionKind, rollout?: TaskRollout) => {
  const task = currentTask.value
  if (!task || (kind === 'release' ? !canPublish.value : !canSaveCheckpoint.value)) return
  const saveContent = kind === 'release' || contentDirty.value
  const blocked = saveContent ? variants.value.find((variant) => variantBlockers(variant).length) : undefined
  if (blocked) {
    publishDialog.value = false
    if (!openedVariant.value && guideLanguages.value.length) {
      editorTab.value = 'variants'
      openVariant(blocked.id, blocked.steps.find((_, index) => stepProblems(blocked, index).blocking.length)?.id)
    }
    notifyError(`${blocked.name || 'Variant'}: ${variantBlockers(blocked)[0]}`)
    return
  }
  saving.value = true
  nameError.value = ''
  try {
    if (nameDirty.value) {
      const name = titleModel.value.trim()
      try {
        const { data } = await taskService.update(task.id, { name })
        updateCurrentTask({ ...task, name: data.name, visibility: data.visibility, archivedAt: data.archivedAt })
        titleModel.value = data.name
      } catch {
        nameError.value = 'The task name could not be saved.'
        editorTab.value = 'task'
        publishDialog.value = false
        notifyError(nameError.value)
        return
      }
    }
    if (!saveContent) {
      notifySuccess('Task name saved.')
      return
    }
    const { data: saved } = await taskService.createVersion(task.id, {
      baseVersionId: task.latestVersionId,
      kind,
      ...(rollout ? { rollout } : {}),
      ...editorContent.value
    })
    updateCurrentTask({
      ...(currentTask.value ?? task),
      latestVersionId: saved.id,
      ...(kind === 'release' ? { latestReleaseId: saved.id, latestReleaseCreatedBy: saved.createdBy } : {})
    })
    latestVersion.value = saved
    if (kind === 'release') latestRelease.value = saved
    versions.value = [saved, ...versions.value]
    currentVersion.value = saved
    selectedVersionId.value = saved.id
    loadedState.value = versionContent(saved)
    publishDialog.value = false
    if (kind === 'release') void loadUsage(task.id)
    notifySuccess(kind === 'release' ? 'Task published.' : 'Task saved.')
  } catch (caught) {
    notifyError((caught as { response?: { data?: { message?: string } } }).response?.data?.message ?? 'The task version could not be saved.')
  } finally {
    saving.value = false
  }
}
const branchTask = async () => {
  const task = currentTask.value
  const version = currentVersion.value
  if (!task || !version || taskActionBusy.value || !(await confirmLeaving())) return
  taskActionBusy.value = true
  try {
    const { data: branch } = await taskService.create({ name: `${task.name} – Branch`, parent: { taskId: task.id, versionId: version.id } })
    updateListTask(branch)
    focusNewTask = branch.id
    await navigateAfterMutation(taskLocation(branch, 'all'))
  } catch {
    notifyError('The task branch could not be created.')
  } finally {
    taskActionBusy.value = false
  }
}
const toggleArchiveTask = async () => {
  const task = currentTask.value
  if (!task || taskActionBusy.value || !(await confirmLeaving())) return
  taskActionBusy.value = true
  try {
    const { data } = await taskService.update(task.id, { archived: !task.archivedAt })
    updateListTask(data)
    if (data.archivedAt) {
      await navigateAfterMutation(listPath(view.value), true)
      notifySuccess('Task moved to Archive.')
    } else {
      await navigateAfterMutation('/tasks', true)
      await navigateToTask(data)
      notifySuccess('Task restored.')
    }
  } catch {
    notifyError('The task archive state could not be changed.')
  } finally {
    taskActionBusy.value = false
  }
}
const loadCatalogs = async () => {
  evaluationWorkflows.value = (await evaluationService.listWorkflows()).data
  languages.value = (await languageService.list(0, 100, { archived: false })).data.items
  const languageReleases = await Promise.all(languages.value.map(async (language) => ({ language, versions: (await languageService.listVersions(language.id, 0, 100)).data.items.filter((version) => version.kind === 'release') })))
  availableLanguageOptions.value = languageReleases.flatMap(({ language, versions: entries }) => entries.map((version) => ({ title: `${language.name} · ${releaseVersionLabel(version)}`, value: versionReferenceKey(language.id, version.id) })))
  languageLabels.value = Object.fromEntries(languageReleases.flatMap(({ language, versions: entries }) => entries.map((version) => [versionReferenceKey(language.id, version.id), `${language.name} ${version.versionNumber}`])))
  // A shared model keeps its releases in collab-kit, where the API cannot check or read a sample solution.
  const models = (await modelService.list(0, 100, { archived: false })).data.items.filter((model) => !linkOf(model.preferences))
  const releases = await Promise.all(models.map(async (model) => ({ model, versions: (await modelService.listVersions(model, 0, 100)).data.items.filter((version) => version.kind === 'release') })))
  solutionOptions.value = releases.flatMap(({ model, versions: entries }) => entries.map((version) => ({ title: `${model.name} · ${version.releaseName ?? `v${version.versionNumber}`}`, value: versionReferenceKey(model.id, version.id), languages: solutionLanguages(version) })))
}

const tourPlan = ref<InstanceType<typeof TourList> | null>(null)
const pageReady = ref(false)
const variantEditor = ref<InstanceType<typeof TaskVariantEditor> | null>(null)
const { tours: pageTours } = useTours()
const tourRunning = computed(() => pageTours.value.some((tour) => tour.active))
const { tourIds } = useTaskTours(
  createTaskTourContext({
    currentTaskId: () => currentTask.value?.id ?? null,
    taskReady: () => comparisonsLoaded.value && !versionLoading.value,
    createDialog,
    newTaskName,
    languageOptions,
    selectedLanguageKeys,
    loadSelectedLanguages,
    elementOptions,
    connectionOptions,
    content: contentModel,
    saved: () => comparisonsLoaded.value && !saving.value && Boolean(currentVersion.value) && !editorDirty.value,
    editorTab,
    solutionReady: () => Boolean(solutionXml.value),
    variants,
    openedVariant,
    openVariant,
    closeVariant: () => {
      openVariantId.value = null
    },
    writeGuideText: (html) => variantEditor.value?.writeText(html)
  }),
  pageReady,
  () => tourPlan.value?.show()
)

watch(() => route.fullPath, () => {
  if (pageReady.value) void syncRoute()
})
onMounted(async () => {
  try {
    await userStore.ensureGlobalRole()
    void loadCatalogs().catch(() => notifyError('The task settings could not be loaded.'))
    await Promise.all([loadTasks(false), loadCollections()])
    await syncRoute()
    pageReady.value = true
  } catch {
    loadingLists.value.active = false
    taskListErrors.value.active = true
    notifyError('The task catalog could not be initialized.')
  }
})
</script>

<style scoped>
.task-view-container {
  height: calc(100dvh - var(--v-layout-top, 0px) - var(--v-layout-bottom, 0px));
  display: flex;
  flex-direction: column;
}
.task-layout {
  display: grid;
  grid-template-columns: minmax(200px, 250px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  align-items: start;
  flex: 1;
  min-height: 0;
  gap: 16px;
}
.task-sidebar,
.task-panel {
  min-width: 0;
}
.task-sidebar {
  max-height: 100%;
  overflow-y: auto;
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 4px;
}
.task-sidebar :deep(.v-list-item--active) {
  color: rgb(var(--v-theme-primary-dark));
}
.task-panel {
  display: flex;
  flex-direction: column;
  max-height: 100%;
}
.task-panel-header {
  flex-shrink: 0;
  padding: 16px 16px 12px;
}
.task-panel-body {
  min-height: 0;
  overflow: auto;
}
.task-catalog-panel {
  align-self: stretch;
  min-height: 0;
}
.task-catalog-panel > .task-panel-body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  overflow: hidden;
}
.task-heading {
  min-width: 0;
  overflow-wrap: anywhere;
}
h2.task-heading {
  flex: 1 1 240px;
}
.task-editor-section {
  display: grid;
  gap: 16px;
  padding: 16px;
}
.task-settings-fields {
  display: grid;
  gap: 16px;
  min-inline-size: 0;
  padding: 0;
  border: 0;
}
.task-setting-field,
.task-behavior-field {
  display: grid;
  justify-items: start;
  gap: 4px;
  min-width: 0;
}
.task-setting-field :deep(.v-input) {
  width: 100%;
}
.task-setting-field__label {
  color: rgba(var(--v-theme-on-surface), 0.66);
  font-size: 14px;
}
.task-rich-editor {
  min-height: 280px;
}
.tour-anchor {
  position: relative;
}
.tour-corner {
  position: absolute;
  top: -6px;
  right: -4px;
}
@media (max-width: 800px) {
  .task-view-container {
    height: auto;
    min-height: calc(100dvh - var(--v-layout-top, 0px) - var(--v-layout-bottom, 0px));
  }
  .task-layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: none;
    gap: 12px;
  }
  .task-sidebar {
    max-height: min(40dvh, 300px);
  }
  .task-panel {
    max-height: none;
  }
  .task-catalog-panel {
    height: clamp(320px, 70dvh, 640px);
  }
  .task-layout:has(.task-back) .task-sidebar {
    display: none;
  }
  h2.task-heading {
    flex-basis: 100%;
  }
}
</style>
