export function fillCatalogWidth(available: number, minimums: number[], preferred: number[]) {
  const widths = [...minimums]
  let spare = Math.max(0, available - minimums.reduce((sum, width) => sum + width, 0))
  for (let index = 1; index < widths.length; index += 1) {
    const extra = Math.min(spare, Math.max(0, preferred[index] - widths[index]))
    widths[index] += extra
    spare -= extra
  }
  widths[0] += spare
  return widths
}

export function catalogBoundary(widths: number[], minimums: number[], index: number) {
  const value = widths.slice(0, index + 1).reduce((sum, width) => sum + width, 0)
  const minimum = minimums.slice(0, index + 1).reduce((sum, width) => sum + width, 0)
  const rightSurplus = widths.slice(index + 1).reduce((sum, width, offset) => sum + width - minimums[index + 1 + offset], 0)
  return { value, minimum, maximum: value + rightSurplus }
}

export function moveCatalogBoundary(widths: number[], minimums: number[], index: number, delta: number) {
  const resized = [...widths]
  const direction = delta < 0 ? -1 : 1
  const recipient = delta < 0 ? index + 1 : index
  let donor = delta < 0 ? index : index + 1
  let remaining = Math.abs(Math.round(delta))

  // Use nearby surplus first. The separator moves while the table width stays fixed.
  while (remaining > 0 && donor >= 0 && donor < resized.length) {
    const transfer = Math.min(remaining, resized[donor] - minimums[donor])
    resized[donor] -= transfer
    resized[recipient] += transfer
    remaining -= transfer
    donor += direction
  }
  return resized
}
