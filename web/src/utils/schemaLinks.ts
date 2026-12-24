import type { RelationalTable } from '@/services/api/types/databaseGeneration'

/** Part of a table that belongs together with something in the diagram; without columns the whole table is meant. */
export interface TableSelection {
  table: string
  columns: string[]
  /** Complete rows, recognized by their primary key. */
  rows: Record<string, string | null>[]
  /** Columns whose values in these rows are the problem itself. */
  violating?: string[]
  /** Shows the rows first, because the person has not picked them in the table. */
  rowsFirst?: boolean
}

/** Columns derived from a relationship refer to the relationship itself. */
export const elementsOf = (schema: RelationalTable[], name: string, columns: string[]): string[] => {
  const table = schema.find(item => item.name === name)
  if (!table) return []
  const found = table.columns.filter(column => columns.includes(column.name)).map(column => column.elementId)
  return [...new Set(found.length ? found : [table.elementId])]
}

/** `elementIds` starts with the selected element, followed by those that contain it; the closest match counts. */
export const tableOf = (schema: RelationalTable[], elementIds: string[]): TableSelection | null => {
  for (const id of elementIds) {
    const own = schema.find(table => table.elementId === id)
    if (own) return { table: own.name, columns: [], rows: [] }
    for (const table of schema) {
      const columns = table.columns.filter(column => column.elementId === id).map(column => column.name)
      if (columns.length) return { table: table.name, columns, rows: [] }
    }
    const holder = schema.find(table => table.foreignKeys.some(key => key.elementId === id))
    if (holder) return { table: holder.name, columns: holder.foreignKeys.filter(key => key.elementId === id).flatMap(key => key.columns), rows: [] }
  }
  return null
}
