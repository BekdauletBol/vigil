import { useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Icon, type IconName } from '../components/Icon'
import { useSession } from '../session/SessionProvider'
import { _t, _tj, lang, setLang } from '../i18n'

const FEATURES: { icon: IconName; color: string; title: string; text: string }[] = [
  {
    icon: 'network',
    color: 'var(--purple)',
    title: _t('Network schemes'),
    text: _t(
      'Round-tripping rings, money mules and layering chains: schemes where every single payment looks normal and only the network gives them away.',
    ),
  },
  {
    icon: 'bolt',
    color: 'var(--orange)',
    title: _t('Скоринг в реальном времени'),
    text: _t('Каждая операция проходит правила и ML-модель аномалий за доли секунды. Дробление, офшоры, криптообменники, высокая частота.'),
  },
  {
    icon: 'network',
    color: 'var(--blue)',
    title: _t('Кейсы и граф связей'),
    text: _t('Подозрительные операции собираются в кейсы без дублей. Граф контрагентов показывает, куда уходят деньги.'),
  },
  {
    icon: 'sparkles',
    color: 'var(--purple)',
    title: _t('AI-аналитик с источниками'),
    text: _t('RAG по базе типологий: заключение по кейсу со ссылками на материалы. Claude, локальная модель или офлайн-режим.'),
  },
  {
    icon: 'waveform',
    color: 'var(--green)',
    title: _t('Live-лента'),
    text: _t('Операции приходят по WebSocket, уведомления о новых кейсах — по SSE. Ничего не нужно обновлять вручную.'),
  },
  {
    icon: 'doc',
    color: 'var(--teal)',
    title: _t('Ваши данные'),
    text: _t('Добавляйте клиентов и операции формой, загружайте CSV-выгрузки или подключайте свою систему по API-ключу.'),
  },
  {
    icon: 'shield',
    color: 'var(--pink)',
    title: _t('Изоляция и аудит'),
    text: _t('Каждое пространство видит только свои данные. Любое изменение статуса кейса записывается в журнал.'),
  },
]

/** Screenshots in the visitor's language: `*.jpg` (English) or `*-ru.jpg`. */
const shot = (name: string) => `/landing/${name}${lang() === 'ru' ? '-ru' : ''}.jpg`

const STEPS = [
  { n: '01', title: _t('Создайте аккаунт'), text: _t('Получите личное пространство — пустое и только ваше.') },
  { n: '02', title: _t('Загрузите данные'), text: _t('Форма, CSV-файл, API-интеграция или тестовые данные в один клик.') },
  { n: '03', title: _t('Разбирайте кейсы'), text: _t('Алерты, граф связей, журнал и AI-заключение по каждому кейсу.') },
]

const CURL = `curl -X POST https://vigil-aml.onrender.com/api/v1/transactions \\
  -H "X-API-Key: vk_…" -H "Content-Type: application/json" \\
  -d '{"external_id": "BANK-42", "sender_id": "CL-001",
       "receiver_id": "CL-777", "amount": 9500000,
       "channel": "swift", "country": "VG"}'`

export function LandingPage() {
  const { enterDemo, user } = useSession()
  const navigate = useNavigate()

  useEffect(() => {
    document.title = _t('Vigil — мониторинг транзакций и AI-аналитик')
  }, [])

  const tryDemo = () => {
    enterDemo()
    navigate('/app')
  }

  return (
    <div className="landing">
      <header className="landing-nav">
        <Link to="/" className="landing-nav__brand">
          <span className="app-icon" style={{ width: 28, height: 28, borderRadius: 7 }}>
            <Icon name="shield" size={16} strokeWidth={2.2} />
          </span>
          Vigil
        </Link>
        <nav className="landing-nav__links">
          <a href="#features">{_tj('Возможности')}</a>
          <a href="#how">{_tj('Как подключить')}</a>
          <a href="https://github.com/BekdauletBol/vigil" target="_blank" rel="noreferrer">
            GitHub
          </a>
        </nav>
        <div className="landing-nav__actions">
          <button
            type="button"
            className="btn btn--plain"
            onClick={() => setLang(lang() === 'en' ? 'ru' : 'en')}
            aria-label={lang() === 'en' ? 'Русский язык' : 'English language'}
          >
            <Icon name="globe" size={15} />
            {lang() === 'en' ? 'RU' : 'EN'}
          </button>
          {user ? (
            <Link to="/app" className="btn btn--filled">{_tj('Открыть приложение')}</Link>
          ) : (
            <>
              <Link to="/login" className="btn btn--plain">{_tj('Войти')}</Link>
              <button type="button" className="btn btn--filled" onClick={tryDemo}>{_tj('Демо')}</button>
            </>
          )}
        </div>
      </header>

      <section className="hero">
        <span className="hero__eyebrow">{_tj('AML · финансовый мониторинг')}</span>
        <h1 className="hero__title">{_tj('Видит схемы')}<br />
          <span className="hero__gradient">{_tj('до того, как они сработают.')}</span>
        </h1>
        <p className="hero__lead">{_tj('Vigil оценивает каждую операцию в реальном времени, собирает подозрительные в кейсы и помогает аналитику разобраться — с AI, который ссылается на источники.')}</p>
        <div className="hero__cta">
          <button type="button" className="btn btn--filled btn--large" onClick={tryDemo}>
            <Icon name="play" size={15} strokeWidth={2.4} />{_tj('Попробовать демо')}</button>
          <Link to={user ? '/app' : '/register'} className="btn btn--gray btn--large">
            {user ? _t('Мои пространства') : _t('Создать аккаунт')}
          </Link>
        </div>
        <p className="caption">{_tj('Демо открывается без регистрации. Все данные синтетические.')}</p>

        <div className="hero__shot">
          <img src={shot("overview-dark")} alt={_t('Дашборд Vigil: операции, алерты и поток в реальном времени')} />
        </div>
      </section>

      <section className="landing-section" id="features">
        <h2 className="landing-h2">{_tj('Всё для работы аналитика — в одном окне.')}</h2>
        <div className="feature-grid">
          {FEATURES.map((f) => (
            <article key={f.title} className="feature">
              <span className="row-icon" style={{ ['--c' as string]: f.color, width: 40, height: 40, borderRadius: 11 }}>
                <Icon name={f.icon} size={22} />
              </span>
              <h3 className="title-3">{f.title}</h3>
              <p className="secondary">{f.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-section showcase">
        <div className="showcase__item">
          <div>
            <h2 className="landing-h2 mt-0">{_tj('Граф связей вместо таблиц.')}</h2>
            <p className="secondary landing-p">{_tj('Субъект в центре, контрагенты вокруг. Толщина — объём, цвет — максимальный риск, стрелка — направление денег. Офшорные юрисдикции подсвечены.')}</p>
          </div>
          <img src={shot("graph")} alt={_t('Граф связей контрагентов по кейсу')} loading="lazy" />
        </div>
        <div className="showcase__item showcase__item--reverse">
          <div>
            <h2 className="landing-h2 mt-0">{_tj('Заключение за минуту.')}</h2>
            <p className="secondary landing-p">{_tj('AI-аналитик подбирает материалы под каждый сработавший признак и пишет заключение со ссылками. Решение всегда остаётся за человеком.')}</p>
          </div>
          <img src={shot("analyst")} alt={_t('AI-аналитик формирует заключение по кейсу')} loading="lazy" />
        </div>
      </section>

      <section className="landing-section" id="how">
        <h2 className="landing-h2">{_tj('Подключите свои данные.')}</h2>
        <div className="steps">
          {STEPS.map((s) => (
            <div key={s.n} className="step">
              <span className="step__n">{s.n}</span>
              <h3 className="title-3">{s.title}</h3>
              <p className="secondary">{s.text}</p>
            </div>
          ))}
        </div>
        <div className="code-card">
          <div className="code-card__bar">
            <i />
            <i />
            <i />
            <span>{_tj('Интеграция с вашей системой')}</span>
          </div>
          <pre>{CURL}</pre>
        </div>
      </section>

      <section className="landing-section landing-final">
        <h2 className="landing-h2">{_tj('Посмотрите сами.')}</h2>
        <div className="hero__cta">
          <button type="button" className="btn btn--filled btn--large" onClick={tryDemo}>{_tj('Попробовать демо')}</button>
          {!user && (
            <Link to="/register" className="btn btn--gray btn--large">{_tj('Создать аккаунт')}</Link>
          )}
        </div>
      </section>

      <footer className="landing-footer">
        <div className="landing-footer__stack">
          {['FastAPI', 'PostgreSQL', 'Redis', 'Celery', 'WebSocket', 'SSE', 'React', 'TypeScript', 'Docker'].map((t) => (
            <span key={t} className="badge">
              {t}
            </span>
          ))}
        </div>
        <p className="caption">{_tj('Vigil — учебный pet-проект Бекдаулета Болатова. Не связан с государственными органами; клиенты, банки и операции в демо сгенерированы.')}</p>
      </footer>
    </div>
  )
}
