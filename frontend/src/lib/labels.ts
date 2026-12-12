import type { AlertStatus, Channel, Severity } from '../api/types'
import { _t } from '../i18n'

export const SEVERITY: Record<Severity, string> = {
  low: _t('Низкий'),
  medium: _t('Средний'),
  high: _t('Высокий'),
  critical: _t('Критический'),
}

export const STATUS: Record<AlertStatus, string> = {
  open: _t('Открыт'),
  investigating: _t('В работе'),
  escalated: _t('Эскалирован'),
  closed: _t('Закрыт'),
}

export const CHANNEL: Record<Channel, string> = {
  transfer: _t('Перевод'),
  card: _t('Карта'),
  cash: _t('Наличные'),
  swift: 'SWIFT',
  p2p: 'P2P',
  crypto: _t('Крипто'),
}

export const COUNTRY: Record<string, string> = {
  KZ: _t('Казахстан'),
  RU: _t('Россия'),
  UZ: _t('Узбекистан'),
  KG: _t('Кыргызстан'),
  AE: _t('ОАЭ'),
  TR: _t('Турция'),
  CN: _t('Китай'),
  VG: _t('Британские Виргинские о-ва'),
  PA: _t('Панама'),
  SC: _t('Сейшелы'),
  KY: _t('Каймановы о-ва'),
}

/** Mirrors the backend demo list of offshore jurisdictions. */
export const OFFSHORE = new Set(['VG', 'KY', 'PA', 'SC', 'BZ'])

/** Allowed workflow transitions — mirrors the backend so the UI can hide invalid actions. */
export const TRANSITIONS: Record<AlertStatus, AlertStatus[]> = {
  open: ['investigating', 'closed'],
  investigating: ['escalated', 'closed', 'open'],
  escalated: ['closed', 'investigating'],
  closed: ['investigating'],
}

export function riskColor(score: number): string {
  if (score >= 85) return 'var(--pink)'
  if (score >= 65) return 'var(--red)'
  if (score >= 40) return 'var(--orange)'
  if (score >= 15) return 'var(--yellow)'
  return 'var(--green)'
}
