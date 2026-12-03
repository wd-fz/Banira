export function fields(event: Event) {
  return new FormData(event.currentTarget as HTMLFormElement)
}

export function text(data: FormData, name: string) {
  const value = data.get(name)
  return typeof value === 'string' ? value : ''
}

export function file(data: FormData, name: string) {
  const value = data.get(name)
  return value instanceof File && value.name ? value : undefined
}
