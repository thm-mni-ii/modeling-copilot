/** The reason the API gives for a failed request. */
export const apiMessage = (cause: unknown, fallback: string) => (cause as { response?: { data?: { message?: string } } }).response?.data?.message ?? fallback
