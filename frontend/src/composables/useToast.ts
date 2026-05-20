import { ref } from 'vue'

export type ToastType = 'success' | 'error' | 'warning' | 'info'

export interface ToastItem {
  id: number
  message: string
  type: ToastType
  duration: number
}

const toasts = ref<ToastItem[]>([])
let nextId = 0

export function useToast() {
  function toast(message: string, type: ToastType = 'info', duration = 3000) {
    const id = ++nextId
    toasts.value.push({ id, message, type, duration })
    if (duration > 0) {
      setTimeout(() => removeToast(id), duration)
    }
  }

  function removeToast(id: number) {
    const idx = toasts.value.findIndex((t) => t.id === id)
    if (idx !== -1) {
      toasts.value.splice(idx, 1)
    }
  }

  function success(message: string, duration = 3000) {
    toast(message, 'success', duration)
  }

  function error(message: string, duration = 4000) {
    toast(message, 'error', duration)
  }

  function warning(message: string, duration = 3000) {
    toast(message, 'warning', duration)
  }

  function info(message: string, duration = 3000) {
    toast(message, 'info', duration)
  }

  return { toasts, toast, removeToast, success, error, warning, info }
}
