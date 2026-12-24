import type { RelationalColumn } from '@/services/api/types/databaseGeneration'

/** `varchar(255)`, `decimal(10, 2)` or the bare type. */
export const typeText = ({ type, length, precision, scale }: Pick<RelationalColumn, 'type' | 'length' | 'precision' | 'scale'>) =>
  length ? `${type}(${length})` : type === 'decimal' && precision ? `decimal(${precision}, ${scale ?? 0})` : type
