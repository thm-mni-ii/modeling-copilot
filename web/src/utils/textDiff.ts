export interface DiffRow {
  kind: 'same' | 'removed' | 'added'
  value: string
}

/** Rows of `before` and `after` in reading order; a changed row appears as removed, then added. */
export const diffRows = (before: string[], after: string[]): DiffRow[] => {
  // common[i][j]: longest common subsequence of before[i..] and after[j..]
  const common = Array.from({ length: before.length + 1 }, () => new Array<number>(after.length + 1).fill(0))
  for (let i = before.length - 1; i >= 0; i--) for (let j = after.length - 1; j >= 0; j--) common[i][j] = before[i] === after[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1])
  const rows: DiffRow[] = []
  let i = 0
  let j = 0
  while (i < before.length || j < after.length) {
    if (i < before.length && j < after.length && before[i] === after[j]) {
      rows.push({ kind: 'same', value: before[i++] })
      j++
    } else if (j >= after.length || (i < before.length && common[i + 1][j] >= common[i][j + 1])) rows.push({ kind: 'removed', value: before[i++] })
    else rows.push({ kind: 'added', value: after[j++] })
  }
  return rows
}
