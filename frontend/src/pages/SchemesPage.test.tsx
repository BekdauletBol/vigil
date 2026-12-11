import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { SchemeDetail } from '../api/types'
import { ToastProvider } from '../components/Toasts'
import { PrefsProvider } from '../theme/PrefsProvider'
import { SchemesPage } from './SchemesPage'

const acc = (id: string, name: string) => ({ id, code: id, name, kind: 'legal' as const, bank: 'Bank', country: 'KZ' })
const accounts = [acc('A', 'ТОО «Альфа»'), acc('B', 'ТОО «Бета»'), acc('C', 'ТОО «Гамма»')]
const hop = (i: number, from: number, to: number, amount: number, risk = 10) => ({
  id: `t${i}`,
  ts: `2026-12-12T0${i}:00:00Z`,
  sender: accounts[from]!,
  receiver: accounts[to]!,
  amount,
  currency: 'KZT',
  channel: 'transfer' as const,
  country: 'KZ',
  purpose: 'Оплата услуг',
  status: 'scored',
  risk_score: risk,
  anomaly_score: 0.1,
  flags: [],
})

const scheme: SchemeDetail = {
  id: 5,
  kind: 'cycle',
  severity: 'critical',
  status: 'open',
  score: 88,
  facts: { hops: 3, sent: 4_000_000, returned: 3_900_000, kept_pct: 97.5, span_hours: 4 },
  total_amount: 11_850_000,
  first_ts: '2026-12-12T01:00:00Z',
  last_ts: '2026-12-12T03:00:00Z',
  detected_at: '2026-12-12T03:01:00Z',
  accounts,
  hops: [hop(1, 0, 1, 4_000_000), hop(2, 1, 2, 3_950_000), hop(3, 2, 0, 3_900_000)],
  missing_hops: 0,
  graph_nodes: [],
  graph_edges: [],
}

const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <PrefsProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/app/schemes" element={<SchemesPage />} />
              <Route path="/app/schemes/:id" element={<SchemesPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </PrefsProvider>
    </QueryClientProvider>,
  )
}

describe('SchemesPage', () => {
  afterEach(() => vi.restoreAllMocks())

  it('lists schemes with counts per kind and opens the money path', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('/schemes/5')) return json(scheme)
      return json({
        items: [scheme],
        total: 1,
        by_kind: { cycle: 1, fan_in_out: 0, layering: 0 },
        by_status: { open: 1, investigating: 0, escalated: 0, closed: 0 },
      })
    })
    renderAt('/app/schemes/5')

    // The story sentence is built from the facts (Russian in tests).
    expect((await screen.findAllByText(/вернулись на него через 3 шага/)).length).toBeGreaterThan(0)
    // The key claim: none of the hops was flagged on its own.
    expect(await screen.findByText('Правила по отдельным операциям отметили 0 из 3 платежей')).toBeInTheDocument()
    expect(screen.getAllByText('ТОО «Гамма»').length).toBeGreaterThan(0)
    expect(screen.getByText(/переслано 98\.8%/)).toBeInTheDocument()
  })
})
