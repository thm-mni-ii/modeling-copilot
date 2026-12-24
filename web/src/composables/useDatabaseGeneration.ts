import { inject, provide, type InjectionKey, type Ref } from 'vue'

/** Only the admin test environment provides this; without it the database panel stays hidden. */
export interface DatabaseGenerationContext {
  /** Saves pending canvas changes and returns the model whose latest version is used. */
  saveModel: () => Promise<string>
  /** What the person selected in the diagram: the element itself, then those that contain it. */
  selectedElementIds: Readonly<Ref<string[]>>
  /** Selects elements in the diagram without reporting them as a selection of the person. */
  selectElements: (ids: string[]) => void
  /** Whether the database is open below the diagram, which then needs less room. */
  docked: Ref<boolean>
}

const key: InjectionKey<DatabaseGenerationContext> = Symbol('DatabaseGeneration')
export const provideDatabaseGeneration = (context: DatabaseGenerationContext) => provide(key, context)
export const useDatabaseGeneration = () => inject(key, null)
