import { onScopeDispose, ref } from 'vue'

/**
 * 页面轮询：避免重叠执行，并在组件作用域销毁时自动清理。
 */
export function usePolling(task: () => void | Promise<void>, intervalMs: number) {
  const running = ref(false)
  let timer: number | null = null
  let executing = false

  async function tick(): Promise<void> {
    if (executing) return
    executing = true
    try {
      await task()
    } finally {
      executing = false
    }
  }

  function start(): void {
    if (timer !== null) return
    timer = window.setInterval(() => void tick(), intervalMs)
    running.value = true
  }

  function stop(): void {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
    running.value = false
  }

  onScopeDispose(stop)
  return { start, stop, running, tick }
}
