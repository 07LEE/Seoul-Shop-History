import { useEffect, useState } from 'react'

type Health = { status: string; database: string }

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch('/api/health')
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then(setHealth)
      .catch((e: Error) => setError(e.message))
  }, [])

  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-2">
      <h1 className="text-2xl font-semibold">골목 흥망사</h1>
      <p className="text-muted-foreground text-sm">
        {error ? `API 연결 실패: ${error}` : health ? `API ${health.status}, DB ${health.database}` : 'API 확인 중'}
      </p>
    </main>
  )
}
