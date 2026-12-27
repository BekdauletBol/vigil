import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, api } from '../api/client'
import { useScheme, useSchemes, useUpdateScheme } from '../api/queries'
import type { AlertStatus, Scheme, SchemeDetail, SchemeKind, Transaction } from '../api/types'
import { ScorePill, SeverityBadge, StatusBadge } from '../components/badges'
import { RiskGauge } from '../components/charts'
import { SegmentedControl } from '../components/controls'
import { CountryTag } from '../components/CountryTag'
import { Icon, type IconName } from '../components/Icon'
import { Empty, Page } from '../components/Layout'
import { NetworkGraph } from '../components/NetworkGraph'
import { Sheet } from '../components/Sheet'
import { useToast } from '../components/Toasts'
import { _t } from '../i18n'
import { formatDateTime, formatKZT, formatRelative } from '../lib/format'
import { STATUS, TRANSITIONS, riskColor } from '../lib/labels'

export const KIND: Record<SchemeKind, { label: string; short: string; icon: IconName; color: string; what: string }> = {
  cycle: {
    label: _t('Round-tripping'),
    short: _t('Ring'),
    icon: 'arrowUp',
    color: 'var(--purple)',
    what: _t('Money leaves an account and comes back to it through a chain of companies.'),
  },
  fan_in_out: {
    label: _t('Money mule'),
    short: _t('Mule'),
    icon: 'people',
    color: 'var(--orange)',
    what: _t('Many people pay into one account, which quickly sends almost everything out.'),
  },
  layering: {
    label: _t('Layering chain'),
    short: _t('Chain'),
    icon: 'transfer',
    color: 'var(--teal)',
    what: _t('Funds pass through several accounts in a row within hours, almost undiminished.'),
  },
}

const KINDS = Object.keys(KIND) as SchemeKind[]
type KindFilter = SchemeKind | 'all'
type StatusFilter = AlertStatus | 'all'

const ACTION: Record<AlertStatus, { label: string; icon: IconName; tone: string }> = {
  investigating: { label: _t('Взять в работу'), icon: 'person', tone: '' },
  escalated: { label: _t('Эскалировать'), icon: 'escalate', tone: 'btn--orange' },
  closed: { label: _t('Закрыть'), icon: 'checkCircle', tone: 'btn--green' },
  open: { label: _t('Вернуть'), icon: 'arrowRight', tone: '' },
}

const name = (s: Scheme, id: unknown) => s.accounts.find((a) => a.id === id)?.name ?? String(id ?? '?')
const kzt = (v: unknown) => formatKZT(Number(v ?? 0), { compact: true })

/** One sentence that tells the story of the scheme from its facts. */
export function schemeStory(s: Scheme): string {
  const f = s.facts
  if (s.kind === 'cycle')
    return _t(
      'Money left {0} and came back to it through {1} hops in {2} h, keeping {3}% of the amount ({4} out, {5} back).',
      s.accounts[0]?.name ?? '?',
      f.hops,
      f.span_hours,
      f.kept_pct,
      kzt(f.sent),
      kzt(f.returned),
    )
  if (s.kind === 'layering')
    return _t(
      '{0} passed through {1} hops in {2} h. Each account forwarded 90–100% of what it received; the longest stop was {3} h.',
      kzt(f.entered),
      f.hops,
      f.span_hours,
      f.max_gap_hours,
    )
  return _t(
    '{0} collected {1} from {2} senders in {3} h, then sent {4}% of it to {5} recipient(s) {6} h later.',
    name(s, f.collector),
    kzt(f.inflow),
    f.senders,
    f.collect_hours,
    f.out_pct,
    f.recipients,
    f.exit_delay_hours,
  )
}

export function SchemesPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const kind = (params.get('kind') ?? 'all') as KindFilter
  const status = (params.get('status') ?? 'all') as StatusFilter
  const toast = useToast()
  const [scanning, setScanning] = useState(false)

  const setParam = (key: string, value: string) =>
    setParams(
      (p) => {
        if (value === 'all') p.delete(key)
        else p.set(key, value)
        return p
      },
      { replace: true },
    )

  const { data, isLoading, refetch } = useSchemes({
    kind: kind === 'all' ? undefined : kind,
    status: status === 'all' ? undefined : status,
  })
  const total = data ? Object.values(data.by_kind).reduce((a, b) => a + b, 0) : undefined

  const scan = async () => {
    setScanning(true)
    try {
      const r = await api.scanSchemes()
      toast({
        title: r.new ? _t('{0} new scheme(s) found', r.new) : _t('No new schemes'),
        text: _t('Scanned {0} recent transactions', r.scanned),
        icon: 'network',
        color: 'var(--accent)',
      })
      refetch()
    } catch (e) {
      toast({ title: _t('Ошибка'), text: e instanceof ApiError ? e.message : String(e), icon: 'alert', color: 'var(--red)' })
    } finally {
      setScanning(false)
    }
  }

  return (
    <Page
      title={_t('Network schemes')}
      subtitle={_t('Laundering patterns that only show up across several payments')}
      actions={
        <button type="button" className="btn btn--tinted" onClick={scan} disabled={scanning}>
          <Icon name="network" size={15} />
          {scanning ? _t('Scanning…') : _t('Scan now')}
        </button>
      }
    >
      <div className="scheme-kinds">
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            className={`card scheme-kind ${kind === k ? 'is-active' : ''}`}
            style={{ ['--c' as string]: KIND[k].color }}
            onClick={() => setParam('kind', kind === k ? 'all' : k)}
            aria-pressed={kind === k}
          >
            <span className="row-icon">
              <Icon name={KIND[k].icon} size={16} />
            </span>
            <span className="scheme-kind__body">
              <span className="row" style={{ justifyContent: 'space-between' }}>
                <span className="headline">{KIND[k].label}</span>
                <span className="title-3 tabular">{data?.by_kind[k] ?? '–'}</span>
              </span>
              <span className="footnote">{KIND[k].what}</span>
            </span>
          </button>
        ))}
      </div>

      <div className="toolbar">
        <SegmentedControl
          label={_t('Статус')}
          className="segmented--scroll"
          value={status}
          onChange={(v) => setParam('status', v)}
          options={[
            { value: 'all' as const, label: _t('Все'), count: total },
            ...(['open', 'investigating', 'escalated', 'closed'] as const).map((s) => ({
              value: s,
              label: STATUS[s],
              count: data?.by_status[s],
            })),
          ]}
        />
      </div>

      <section className="card card--flush" aria-busy={isLoading}>
        {isLoading &&
          Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton" style={{ height: 44, margin: '14px 18px' }} />)}
        {data && data.items.length === 0 && (
          <Empty
            icon="network"
            title={_t('No schemes yet')}
            text={_t('The scan runs every minute over recent transactions. Add data or run the simulator.')}
          />
        )}
        {data?.items.map((s) => (
          <button
            key={s.id}
            type="button"
            className="alert-row"
            style={{ ['--c' as string]: KIND[s.kind].color }}
            onClick={() => navigate({ pathname: `/app/schemes/${s.id}`, search: params.toString() })}
          >
            <span className="alert-row__stripe" />
            <span className="alert-row__id hide-sm">#{s.id}</span>
            <span className="alert-row__subject">
              <span className="row" style={{ gap: 8 }}>
                <ScorePill score={s.score} />
                <span className="truncate" style={{ fontWeight: 600 }}>
                  {KIND[s.kind].label} · {s.accounts.length} {_t('accounts')}
                </span>
              </span>
              <span className="caption truncate" style={{ display: 'block', marginTop: 3 }}>
                {schemeStory(s)}
              </span>
            </span>
            <span className="hide-md row wrap" style={{ gap: 6 }}>
              <SeverityBadge severity={s.severity} />
              <StatusBadge status={s.status} />
            </span>
            <span className="alert-row__amount">{formatKZT(s.total_amount, { compact: true })}</span>
            <span className="hide-md hide-sm footnote">{formatRelative(s.last_ts)}</span>
            <Icon name="chevronRight" size={14} className="list-row__chevron hide-sm" />
          </button>
        ))}
      </section>

      {id && <SchemeSheet id={Number(id)} onClose={() => navigate({ pathname: '/app/schemes', search: params.toString() })} />}
    </Page>
  )
}

type Tab = 'path' | 'graph'

export function SchemeSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: s, isLoading, isError } = useScheme(id)
  const [tab, setTab] = useState<Tab>('path')
  const update = useUpdateScheme()
  const toast = useToast()
  const navigate = useNavigate()

  const transition = (status: AlertStatus) =>
    update.mutate(
      { id, status },
      {
        onSuccess: () => toast({ title: _t('Scheme #{0}: {1}', id, STATUS[status]), icon: ACTION[status].icon, color: 'var(--green)' }),
        onError: (e) =>
          toast({ title: _t('Не удалось изменить статус'), text: e instanceof ApiError ? e.message : String(e), icon: 'alert', color: 'var(--red)' }),
      },
    )

  return (
    <Sheet
      title={
        <span className="row">
          {_t('Scheme #{0}', id)}
          {s && <StatusBadge status={s.status} />}
        </span>
      }
      onClose={onClose}
      actions={
        <button type="button" className="btn btn--tinted" onClick={() => navigate(`/app/analyst?scheme=${id}`)}>
          <Icon name="sparkles" size={15} />
          <span className="hide-sm">{_t('AI analysis')}</span>
        </button>
      }
    >
      {isLoading && <div className="skeleton" style={{ height: 320 }} />}
      {isError && <div className="empty">{_t('Scheme not found')}</div>}
      {s && (
        <>
          <div className="card detail-hero">
            <RiskGauge score={s.score} size={104} color={riskColor(s.score)} />
            <div className="detail-hero__main">
              <div className="row wrap" style={{ gap: 6, marginBottom: 6 }}>
                <SeverityBadge severity={s.severity} />
                <span className="caption">
                  {_t('detected')} {formatRelative(s.detected_at)}
                </span>
              </div>
              <div className="title-3">{KIND[s.kind].label}</div>
              <div className="subhead">{schemeStory(s)}</div>
            </div>
            <div className="detail-hero__actions">
              {TRANSITIONS[s.status].map((st) => (
                <button
                  key={st}
                  type="button"
                  className={`btn ${st === 'investigating' || st === 'escalated' ? 'btn--filled' : 'btn--tinted'} ${ACTION[st].tone}`}
                  onClick={() => transition(st)}
                  disabled={update.isPending}
                >
                  <Icon name={ACTION[st].icon} size={15} strokeWidth={2.1} />
                  {ACTION[st].label}
                </button>
              ))}
            </div>
          </div>

          <HiddenNote scheme={s} />

          <SegmentedControl
            label={_t('Раздел кейса')}
            value={tab}
            onChange={setTab}
            options={[
              { value: 'path', label: _t('Money path'), count: s.hops.length },
              { value: 'graph', label: _t('Связи') },
            ]}
          />
          {tab === 'path' && <MoneyPath scheme={s} />}
          {tab === 'graph' && <NetworkGraph nodes={s.graph_nodes} edges={s.graph_edges} />}
        </>
      )}
    </Sheet>
  )
}

/** The core argument of the feature: one payment at a time, nothing looked wrong. */
function HiddenNote({ scheme }: { scheme: SchemeDetail }) {
  const flagged = scheme.hops.filter((h) => h.risk_score >= 65).length
  return (
    <div className="card scheme-note" style={{ ['--c' as string]: flagged ? 'var(--orange)' : 'var(--accent)' }}>
      <Icon name="eye" size={18} />
      <div>
        <div className="headline">
          {_t('Per-transaction rules flagged {0} of {1} payments', flagged, scheme.hops.length)}
        </div>
        <div className="footnote">
          {flagged === 0
            ? _t('One at a time these payments look ordinary. Only the network view shows the scheme.')
            : _t('Some hops raised alerts on their own, but the scheme as a whole is only visible in the network view.')}
          {scheme.missing_hops > 0 && ' ' + _t('{0} older payment(s) were removed by data retention.', scheme.missing_hops)}
        </div>
      </div>
    </div>
  )
}

/** Total of the consecutive payments around `i` that go between the same two accounts. */
export function hopTotal(hops: SchemeDetail['hops'], i: number): number {
  const same = (j: number) => hops[j]?.sender.id === hops[i]?.sender.id && hops[j]?.receiver.id === hops[i]?.receiver.id
  let from = i
  let to = i
  while (same(from - 1)) from--
  while (same(to + 1)) to++
  return hops.slice(from, to + 1).reduce((sum, h) => sum + h.amount, 0)
}

function MoneyPath({ scheme }: { scheme: SchemeDetail }) {
  const hops = scheme.hops
  const collector = scheme.kind === 'fan_in_out' ? String(scheme.facts.collector) : null
  return (
    <div className="list-group money-path">
      {hops.map((h, i) => {
        const prev = hops[i - 1]
        const gapH = prev ? (new Date(h.ts).getTime() - new Date(prev.ts).getTime()) / 3_600_000 : null
        const samePair = prev && prev.sender.id === h.sender.id && prev.receiver.id === h.receiver.id
        // a hop can be split into several payments: compare whole hops, not single parts
        const kept = prev && !samePair && scheme.kind !== 'fan_in_out' ? Math.round((hopTotal(hops, i) / hopTotal(hops, i - 1)) * 1000) / 10 : null
        const isExit = collector !== null && h.sender.id === collector
        return (
          <div key={h.id} className={`list-row money-path__hop ${isExit ? 'is-exit' : ''}`}>
            <span className="money-path__step tabular">{i + 1}</span>
            <span className="money-path__body">
              <span className="row wrap" style={{ gap: 6 }}>
                <b className="truncate">{h.sender.name}</b>
                <Icon name="arrowRight" size={13} />
                <CountryTag code={h.receiver.country} />
                <b className="truncate">{h.receiver.name}</b>
              </span>
              <span className="caption">
                {formatDateTime(h.ts)} · {h.channel.toUpperCase()} · {h.purpose || '—'}
                {gapH !== null && ` · ${_t('+{0} h after the previous hop', gapH.toFixed(1))}`}
                {kept !== null && ` · ${_t('{0}% forwarded', kept)}`}
              </span>
            </span>
            <span className="money-path__amount">
              <b className="tabular">{formatKZT(h.amount)}</b>
              <RiskTag tx={h} />
            </span>
          </div>
        )
      })}
    </div>
  )
}

function RiskTag({ tx }: { tx: Transaction }) {
  return (
    <span className="caption tabular" style={{ color: riskColor(tx.risk_score) }} title={_t('Per-transaction risk score')}>
      {_t('risk {0}', tx.risk_score)}
    </span>
  )
}
