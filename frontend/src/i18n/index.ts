/**
 * Tiny i18n: `t()` is a plain function (no hooks), so it also works in module-level
 * constants and helpers. Switching language saves the choice and reloads the page.
 *
 * Keys are the original source strings: Russian in the original screens, English in newer
 * ones. Each dictionary maps keys to its language; a missing entry falls back to the key.
 * `{0}`, `{1}`… are positional placeholders.
 */
import { EN } from './en'
import { RU } from './ru'

export type Lang = 'en' | 'ru'
const KEY = 'vigil.lang'

function initial(): Lang {
  if (import.meta.env.MODE === 'test') return 'ru' // the original component tests assert Russian copy
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'en' || saved === 'ru') return saved
  } catch {
    /* storage unavailable */
  }
  return 'en'
}

let current: Lang = initial()
if (typeof document !== 'undefined') document.documentElement.lang = current

export const lang = () => current
export const locale = () => (current === 'ru' ? 'ru-RU' : 'en-US')

export function setLang(next: Lang) {
  if (next === current) return
  try {
    localStorage.setItem(KEY, next)
  } catch {
    /* storage unavailable */
  }
  window.location.reload()
}

/** Only for tests and the language switcher preview. */
export function _setLangForTests(next: Lang) {
  current = next
}

const fill = (s: string, args: unknown[]) => s.replace(/\{(\d+)\}/g, (m, i) => (i < args.length ? String(args[+i]) : m))

export function t(key: string, ...args: unknown[]): string {
  const dict = current === 'en' ? EN : RU
  return fill(dict[key] ?? key, args)
}

/** Translate a fragment of JSX text while keeping its surrounding whitespace. */
export function tx(fragment: string): string {
  const m = fragment.match(/^(\s*)([\s\S]*?)(\s*)$/)!
  return (m[1] ?? '') + t(m[2] ?? '') + (m[3] ?? '')
}

// ---- data from the server -------------------------------------------------

const PHRASES: [RegExp, string][] = Object.entries(EN)
  .filter(([k]) => k.length > 3 && /[А-Яа-яЁё]/.test(k) && !k.includes('{'))
  .sort((a, b) => b[0].length - a[0].length)
  .map(([k, v]): [RegExp, string] => [new RegExp(k.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g'), v.trim()])

const TRANSLIT: Record<string, string> = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'yo', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k',
  л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'kh', ц: 'ts',
  ч: 'ch', ш: 'sh', щ: 'shch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya',
  ә: 'a', ғ: 'g', қ: 'q', ң: 'ng', ө: 'o', ұ: 'u', ү: 'u', һ: 'h', і: 'i',
}

export function transliterate(s: string): string {
  return s.replace(/[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]/g, (ch) => {
    const lower = ch.toLowerCase()
    const out = TRANSLIT[lower] ?? ch
    return ch === lower ? out : out.charAt(0).toUpperCase() + out.slice(1)
  })
}

const LEGAL_FORMS: [RegExp, string][] = [
  [/(^|[\s([*_«"])ТОО(?=\s|$)/gu, '$1LLP'],
  [/(^|[\s([*_«"])АО(?=\s|$)/gu, '$1JSC'],
  [/(^|[\s([*_«"])ИП(?=\s|$)/gu, '$1IE'],
]

/** Server text in English mode: known phrases translated, names transliterated. */
export function localizeText(s: string): string {
  if (current !== 'en' || !/[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(s)) return s
  const exact = EN[s]
  if (exact !== undefined) return exact
  let out = s
  for (const [re, en] of LEGAL_FORMS) out = out.replace(re, en)
  for (const [re, en] of PHRASES) out = out.replace(re, en)
  return transliterate(out)
}

const SKIP_KEYS = new Set(['id', 'code', 'external_id', 'tax_id', 'api_key', 'token'])

/** Deep-localize a JSON response (strings only; ids and codes untouched). */
export function localizeData<T>(value: T, key?: string): T {
  if (current !== 'en') return value
  if (typeof value === 'string') return (key && SKIP_KEYS.has(key) ? value : localizeText(value)) as T
  if (Array.isArray(value)) return value.map((v) => localizeData(v)) as T
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value)) out[k] = localizeData(v, k)
    return out as T
  }
  return value
}

/** Plural form: Russian has three, English two. */
export function plural(n: number, forms: [string, string, string]): string {
  if (current === 'en') return t(n === 1 ? forms[0] : forms[2])
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return forms[0]
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return forms[1]
  return forms[2]
}

// Short aliases used across components (gettext-style), chosen so they never clash with the
// common `t` / `tx` variable names for transactions.
export const _t = t
export const _tj = tx
