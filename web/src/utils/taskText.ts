/** Plain text of a task as the language models read it. */
export const taskText = (html: string) =>
  // Block elements would otherwise run into each other.
  (new DOMParser().parseFromString(html.replace(/<\/(p|h\d|li)>/g, '\n$&'), 'text/html').body.textContent ?? '').trim().slice(0, 10_000)
