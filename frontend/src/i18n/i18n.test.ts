import { afterEach, describe, expect, it } from 'vitest'
import { _setLangForTests, localizeData, localizeText, plural, t, transliterate } from '.'

describe('i18n', () => {
  afterEach(() => _setLangForTests('ru'))

  it('translates Russian source strings and fills placeholders', () => {
    _setLangForTests('en')
    expect(t('Новый алерт #{0} · {1}', 7, 'High')).toBe('New alert #7 · High')
    expect(t('Network schemes')).toBe('Network schemes')
    _setLangForTests('ru')
    expect(t('Network schemes')).toBe('Сетевые схемы')
    expect(t('Новый алерт #{0} · {1}', 7, 'Высокий')).toBe('Новый алерт #7 · Высокий')
  })

  it('localizes server text: exact phrases, embedded phrases, legal forms, names', () => {
    _setLangForTests('en')
    expect(localizeText('Офшорная юрисдикция')).toBe('Offshore jurisdiction')
    expect(localizeText('Статус: Открыт → В работе')).toBe('Status: Open → Investigating')
    expect(localizeText('ТОО «Тенгри Капитал»')).toBe('LLP «Tengri Kapital»')
    expect(transliterate('Жумабаев Айдар')).toBe('Zhumabaev Aydar')
    expect(localizeText('already English')).toBe('already English')
  })

  it('leaves ids and codes untouched in API data', () => {
    _setLangForTests('en')
    const out = localizeData({ id: 'АБВ', code: 'КЛ-1', name: 'Касымов', flags: [{ title: 'Круглая сумма' }] })
    expect(out).toEqual({ id: 'АБВ', code: 'КЛ-1', name: 'Kasymov', flags: [{ title: 'Round amount' }] })
  })

  it('does nothing to data in Russian mode', () => {
    const data = { name: 'Касымов' }
    expect(localizeData(data)).toBe(data)
  })

  it('pluralizes by language', () => {
    const forms: [string, string, string] = ['алерт', 'алерта', 'алертов']
    expect(plural(3, forms)).toBe('алерта')
    _setLangForTests('en')
    expect(plural(1, ['case', 'cases', 'cases'])).toBe('case')
    expect(plural(21, ['case', 'cases', 'cases'])).toBe('cases')
  })
})

describe('streamed text', () => {
  afterEach(() => _setLangForTests('ru'))
  it('translates a legal form at the end of a streamed chunk', () => {
    _setLangForTests('en')
    expect(localizeText('Деньги ушли со счёта ИП')).toMatch(/IE$/)
  })
})

describe('markdown around names', () => {
  afterEach(() => _setLangForTests('ru'))
  it('translates a legal form right after bold markers', () => {
    _setLangForTests('en')
    expect(localizeText('Деньги ушли со счёта **ИП «Есенова»**')).toBe('Dengi ushli so schyota **IE «Esenova»**')
  })
})
