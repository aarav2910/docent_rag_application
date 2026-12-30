import { useEffect, useState } from 'react'

const SLOW_MS = 5000

/** Shown when loading is slow, usually because the free server was asleep. */
export const SLOW_MESSAGE = 'Waking the server, this can take a minute.'

/** True once `loading` has stayed true for 5 seconds. */
export function useSlow(loading: boolean): boolean {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!loading) return
    const timer = setTimeout(() => setSlow(true), SLOW_MS)
    return () => {
      clearTimeout(timer)
      setSlow(false)
    }
  }, [loading])
  return loading && slow
}
