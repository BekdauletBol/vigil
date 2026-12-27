# Vigil — AML monitoring that sees the scheme, not just the payment

Vigil scores bank transactions in real time, finds **money-laundering schemes that span many
payments** (round-tripping rings, money mules, layering chains), and helps the analyst work each
case with an AI that cites its sources. English and Russian UI.

**Pitch video (60 s):** https://youtu.be/gTf5kIHOvSo

**Live demo:** https://vigil-aml.onrender.com (no sign-up; free tier, the first request can take
about a minute to wake the service) · [API docs](https://vigil-aml.onrender.com/api/docs)

> All clients, banks and transactions are synthetic. Thresholds and the knowledge base are
> for training and are not regulatory documents.

![Network schemes](docs/screenshots/schemes.png)

<table>
  <tr>
    <td><img src="docs/screenshots/scheme-path.png" alt="A round-tripping ring: the money path"></td>
    <td><img src="docs/screenshots/scheme-graph.png" alt="A money mule: the link graph"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/analyst-scheme.png" alt="The AI analyst explains a scheme"></td>
    <td><img src="docs/screenshots/scheme-path-light.png" alt="A layering chain, light theme"></td>
  </tr>
</table>

## The problem

Transaction monitoring rules look at one payment at a time: is it above the threshold, is it
offshore, is it at 3 a.m. Real laundering is built to pass exactly that test. A ring of four
companies sends 3.4M ₸ around and back in nine hours; ten people each send 300K ₸ to one
student, who moves 3M ₸ to a crypto exchange an hour later. Every single payment is ordinary.
The scheme only exists in the graph of who paid whom, in what order and how fast.

In the demo data, the per-transaction rules flag **0 of 4** payments of a typical planted
ring. Vigil's network scan finds it.

## Silicon Valley Buildathon: what was built during the event

Vigil's base (real-time scoring with rules and an ML model, case management, the counterparty
graph, the RAG analyst, a Russian-only UI) was built before the event; its commits are dated
2 November 2026. Everything below was built during the buildathon (commits from 12 December 2026):

- **Network scheme detection** (`backend/app/services/network.py`): three detectors over the
  transaction graph, a `schemes` table and migration, `/api/v1/schemes` (list, detail with the
  ordered money path and graph, status workflow, rescan), a background scan every minute,
  a scan after CSV import, and live SSE notifications.
- **Network schemes screen**: counts per pattern, the story of each scheme in one sentence,
  "per-transaction rules flagged N of M payments", the money path hop by hop with timing and
  % forwarded, the link graph, and the case workflow.
- **AI analyst for schemes**: the analyst explains a scheme step by step, with three new
  typology documents (round-tripping, money mules, layering) in the knowledge base.
- **English UI** with a language switch, an English knowledge base, and an analyst that
  answers in the UI language. The existing Russian copy was wrapped by a TypeScript AST codemod.
- **A simulator that plays schemes live**, so the demo keeps producing fresh ones.
- **A reproducible evaluation** of the detectors, and an evasion test that found and fixed a real
  hole in them (below, 27 December 2026).

## How the detectors work

Pure functions over a list of edges (`sender → receiver, amount, time`), no I/O, unit-tested.

| Pattern | What it looks for |
|---|---|
| **Round-tripping** | Money that leaves an account and returns to it through 3–5 hops, each hop strictly later than the previous one, within 72 h; each hop forwards 90–100% of the previous one. |
| **Layering chain** | Three or more hops in a row where each account forwards 90–100% of what it received within 3 hours. Chains that are mostly part of a found ring are dropped. |
| **Money mule** | Anchored on a large outgoing payment: looking back, a burst of 5+ senders whose similar-sized payments (value-weighted) arrive at 3× the account's usual pace, and 70–115% of the collected amount leaves to one or two recipients. |

Amounts are fractions of the reporting threshold, so the rules carry over to another currency.
The scan reads the most recent 60,000 transactions of a workspace and is idempotent: a scheme
is identified by a fingerprint of its transactions.

## Measured quality

`cd backend && uv run python -m scripts.eval_network`

| Scenario | Result |
|---|---|
| 50,000 random payments among 80 accounts in 24 h (no schemes), 5 seeds | 8.6 schemes flagged on average (5 to 13), 0 mules; scan 0.3 s |
| 12 h of live-demo traffic (22,135 payments) with 63 planted schemes | rings **24/24**, chains **19/19**, mules **17/20**; scan 0.3 s |

In the live run, the scan also finds 25 rings and chains that nobody planted. They are made of
real hops from different planted schemes passing through the same accounts, so money really did
move that way. The background-only run is far denser per account than real banking and shows the
false-positive rate on ordinary traffic.

### What testing changed: launderers who adapt

Finding our own simulator's schemes proves little, so `python -m scripts.eval_evasion 200` changes
one thing about each scheme, the way someone who knows the rules would, and plants it in fresh
background traffic with 200 seeds. The first run was sobering: **sending every hop in two payments
hid nine rings out of ten.** No single payment then forwards 90–100% of the previous one.

The fix joins payments between the same two accounts that follow each other within 45 minutes and
searches again. Joining everything doubled the false positives (17.4 per 50,000 background payments
instead of 7.8), so the parts must be comparable in size and at least two hops must be split. That
keeps them at 8.6.

| A launderer who… | Rings before → now | Chains before → now |
|---|---|---|
| plays it as the simulator does | 200 → 200 of 200 | 200 → 200 of 200 |
| splits each hop in two | **22 → 193** | **30 → 195** |
| splits each hop in three, at random | 13 → 66 | 15 → 84 |
| keeps 8% at every hop | 94 (unchanged) | 116 (unchanged) |
| keeps 15% at every hop | 0 (unchanged) | 0 (unchanged) |
| moves five times slower | 200 (unchanged) | 32 (unchanged) |

Mules: 196 of 200 as simulated, 192 if the mule keeps 25%, 183 with three exits, and **0 of 200** if
the money is collected over a day. The zeros are open problems, not footnotes.

## Stack

Python 3.12, FastAPI, SQLAlchemy 2 (async), PostgreSQL, Alembic, Redis, Celery · React 19,
TypeScript, TanStack Query · WebSocket and SSE · RAG (TF-IDF, offline) with Claude, Ollama or an
offline analyst · IsolationForest · pytest and Vitest · Docker, GitHub Actions.

## Run it

```bash
docker compose up --build          # the full stack: http://localhost:8080
```

Without Docker: `cd backend && uv sync && uv run uvicorn app.main:app` with
`DATABASE_URL=sqlite+aiosqlite:///./vigil.db EVENT_BUS=memory SCORING_MODE=inline CREATE_TABLES=true EMBEDDED_SIMULATOR=true`,
and `cd frontend && npm ci && npm run dev`. Tests: `uv run pytest` and `npm test`.

---

## На русском

**Новое (декабрь 2026):** поиск сетевых схем — круговые переводы, дропы-сборщики, цепочки
транзита, которые видны только по нескольким платежам; английский интерфейс с переключателем языка.


Fullstack-проект: система финансового мониторинга, которая в реальном времени принимает
банковские операции, оценивает их риск (правила + ML), заводит кейсы на подозрительные
операции и помогает аналитику разбирать их с помощью LLM (RAG).
Интерфейс сделан по Apple Human Interface Guidelines.

**Живое демо:** https://vigil-aml.onrender.com · [Swagger](https://vigil-aml.onrender.com/api/docs)
<sub>(бесплатный тариф Render: после простоя первый запрос будит сервис ~1 минуту)</sub>

[![CI](https://github.com/BekdauletBol/vigil/actions/workflows/ci.yml/badge.svg)](https://github.com/BekdauletBol/vigil/actions/workflows/ci.yml)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/BekdauletBol/vigil)

> Все клиенты, банки и операции сгенерированы синтетически. Пороговые значения и база
> знаний учебные и не являются нормативными документами.

![Лендинг](docs/screenshots/landing.jpg)

![Обзор](docs/screenshots/overview.png)

<table>
  <tr>
    <td><img src="docs/screenshots/graph.png" alt="Граф связей по кейсу"></td>
    <td><img src="docs/screenshots/analyst.png" alt="AI-аналитик"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/live.png" alt="Live-лента по WebSocket"></td>
    <td><img src="docs/screenshots/overview-dark.png" alt="Тёмная тема"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/alert.png" alt="Карточка кейса"></td>
    <td><img src="docs/screenshots/palette.png" alt="Палитра команд ⌘K"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/onboarding.png" alt="Онбординг пустого пространства"></td>
    <td><img src="docs/screenshots/import.png" alt="Импорт CSV с отчётом по строкам"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/screenshots/integration.png" alt="API-ключ и интеграция"></td>
  </tr>
</table>
<p align="center"><img src="docs/screenshots/mobile.png" width="300" alt="Мобильная версия"></p>

## Что внутри

| | |
|---|---|
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2 (async), PostgreSQL, Alembic, Redis, Celery |
| **Realtime** | WebSocket (лента операций), Server-Sent Events (алерты, стриминг ответа LLM), Redis Pub/Sub |
| **AI / ML** | RAG по базе знаний (TF-IDF, офлайн), провайдеры Claude / Ollama (локальная модель) / офлайн-мок, IsolationForest для аномалий |
| **Frontend** | React 19, TypeScript (strict), React Router, TanStack Query, собственная дизайн-система по Apple HIG, SVG-графики без библиотек |
| **Тесты** | pytest (API, WebSocket, SSE, правила, RAG; SQLite и PostgreSQL), Vitest + Testing Library (компоненты, хуки, стриминг) |
| **DevOps** | Docker (multi-stage, non-root), docker-compose, nginx (WS/SSE-прокси), GitHub Actions, GitLab CI |

## Архитектура

```mermaid
flowchart LR
    SIM[Симулятор банка] -- "POST /transactions" --> API
    subgraph Backend
      API[FastAPI] -- "task" --> Q[(Redis broker)]
      Q --> W[Celery worker<br/>правила + ML]
      W -- "INSERT alerts" --> PG[(PostgreSQL)]
      API <--> PG
      W -- "publish" --> PS[(Redis Pub/Sub)]
      PS --> API
      BEAT[Celery beat] --> Q
    end
    API -- "WebSocket: операции" --> UI
    API -- "SSE: алерты" --> UI
    API -- "SSE: ответ LLM" --> UI
    UI[React SPA] -- "REST" --> API
    API -. "RAG" .-> LLM{{Claude / Ollama / mock}}
```

**Поток операции.** Внешняя система шлёт транзакцию на `POST /api/v1/transactions`
(идемпотентно по `external_id`) → API сохраняет её и ставит задачу в Celery →
воркер считает признаки (частота за 10 минут, повторы сумм у порога, возраст счёта, ПДЛ,
юрисдикция), прогоняет правила и ML-модель, при риске ≥ 65 создаёт алерт →
публикует событие в Redis → все реплики API раздают его клиентам по WebSocket и SSE.

## Демо и свои данные

- **Попробовать демо** — кнопка на главной открывает общее «Демо-банк» пространство без регистрации:
  симулятор шлёт операции, кейсы уже наполовину разобраны.
- **Своё пространство** — после регистрации (email + пароль) вы получаете пустое личное пространство.
  Данные изолированы: чужие пространства недоступны (404), без токена — 401. Можно завести несколько пространств.
- **Как попадают данные** — так же, как в реальной системе мониторинга:
  1. **API-интеграция** — выпустите API-ключ в настройках и шлите операции из своей системы
     (`X-API-Key`, идемпотентно по `external_id`). Ключ хранится только в виде SHA-256-хеша и показывается один раз.
  2. **Импорт CSV** — выгрузка из банка; ошибки возвращаются построчно, неизвестные клиенты создаются автоматически.
  3. **Формы** — добавить клиента и провести операцию вручную, сразу увидеть риск.
  4. **Тестовые данные и симулятор** — 25 клиентов и сутки истории в один клик, живой поток на 30 минут.

```bash
curl -X POST https://vigil-aml.onrender.com/api/v1/transactions \
  -H "X-API-Key: vk_…" -H "Content-Type: application/json" \
  -d '{"external_id": "BANK-42", "sender_id": "CL-00001", "receiver_id": "CL-00002",
       "amount": 9500000, "channel": "swift", "country": "VG"}'
```

## Возможности

- **Обзор** — KPI за сутки, поток операций по минутам, «кольца» состояния очереди, типологии и каналы.
- **Live-лента** — операции по WebSocket сразу после скоринга: пауза с буфером, фильтры,
  индикатор соединения с задержкой (ping/pong), автопереподключение с экспоненциальной задержкой и jitter.
- **Алерты** — очередь кейсов с фильтрами в URL; повторные операции клиента по той же
  типологии в течение часа прикрепляются к открытому кейсу, а не плодят новые; карточка кейса: вклад каждого признака в риск,
  **граф связей** контрагентов (SVG), операции за 7 дней, журнал аудита и комментарии.
  Смена статуса — оптимистичное обновление с откатом, если сервер отклонил переход (`409`).
- **AI-аналитик** — чат со стримингом по SSE (`fetch` + `ReadableStream`), отмена генерации,
  ссылки на источники `[1]`, автоматическое заключение по кейсу.
- **Уведомления** — новые критические алерты приходят по SSE баннером в стиле iOS.
- **⌘K** — палитра команд в стиле Spotlight: разделы, действия, поиск кейсов.
- **Настройки** — тема (авто/светлая/тёмная), акцентный цвет, уменьшение движения, статус БД и Redis.
- Адаптивность: sidebar на десктопе → tab bar на телефоне, sheet снизу с «грабером».

## Скоринг риска

Правила (`backend/app/services/risk.py`) — чистые функции, покрытые тестами:

| Признак | Вес |
|---|---|
| Операция ≥ порога | 35 |
| Дробление: сумма 85–99% порога, вес растёт с каждым повтором за 10 минут | 15 → 55 |
| Офшорная юрисдикция | 25 |
| Криптообменник | 20 |
| Высокая частота (≥ 4 операций за 10 минут) | 20 |
| Крупные наличные / новый счёт / ПДЛ / ночное время / круглая сумма | 6–15 |
| Аномалия по ML (IsolationForest) | до 20 |

Итог 0–100 → уровень: `low < 40 ≤ medium < 65 ≤ high < 85 ≤ critical`.

## AI: RAG и провайдеры

1. Перед ответом сервер загружает кейс (факты, связи, последние операции) и ищет
   3 фрагмента в базе знаний (`backend/app/ai/knowledge/*.md`) — TF-IDF по символьным
   n-граммам хорошо работает с русской морфологией и не требует внешних эмбеддингов.
2. Поиск идёт по каждому сработавшему признаку отдельно (один источник на сигнал), затем по вопросу.
3. Кейс и фрагменты передаются модели в тегах `<case>` и `<knowledge>`; системный промпт
   требует ссылаться на источники и не делать выводов о виновности.
4. Провайдер выбирается переменной `LLM_PROVIDER`:
   - `anthropic` — Claude через официальный SDK (`ANTHROPIC_API_KEY`);
   - `ollama` — локальная модель, данные не покидают контур (`docker compose --profile ollama up`);
   - `mock` — офлайн-аналитик по шаблону, чтобы демо работало без ключей;
   - `auto` (по умолчанию) — Claude при наличии ключа, иначе mock.

## Запуск

### Docker (весь стек)

```bash
docker compose up -d --build
```

- UI — http://localhost:8080
- Swagger — http://localhost:8080/api/docs

Поднимаются PostgreSQL, Redis, API (миграции и сид при старте), Celery worker и beat,
симулятор банка и nginx с фронтендом. С ключом Claude:

```bash
ANTHROPIC_API_KEY=sk-ant-... docker compose up -d
```

### Демо в одном контейнере (Render, Fly, HF Spaces)

`Dockerfile.demo` собирает фронтенд и бэкенд в один образ: FastAPI отдаёт и API, и SPA,
база — SQLite, шина событий — in-memory, скоринг — в запросе, симулятор встроен.
Redis и Celery не нужны, образ укладывается в 512 МБ. `render.yaml` описывает
сервис для деплоя в один клик. Чтобы аккаунты пользователей переживали перезапуски,
задайте `DATABASE_URL` любой PostgreSQL (например, бесплатный [Neon](https://neon.tech)) —
адреса вида `postgres://…?sslmode=require` приводятся к asyncpg автоматически, миграции
применяются при старте, а история демо старше 48 часов удаляется сама.

```bash
docker build -f Dockerfile.demo -t vigil-demo . && docker run -p 8000:8000 vigil-demo
```

### Локально, без Docker

```bash
make dev-api   # FastAPI на SQLite, in-memory шина, встроенный симулятор
make dev-web   # Vite на http://localhost:5173
```

### Тесты и линтеры

```bash
make test      # pytest + vitest
make lint      # ruff + eslint + tsc
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://vigil:vigil@localhost:5432/vigil uv run pytest
```

## API

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/api/v1/auth/register` · `/auth/login` · `GET /auth/me` | Регистрация и вход (JWT), список пространств |
| `GET` `POST` `PATCH` | `/api/v1/workspaces` | Пространства: создать, переименовать, включить симулятор |
| `POST` | `/api/v1/workspaces/{id}/api-key` | Выпустить API-ключ (показывается один раз) |
| `POST` `DELETE` | `/api/v1/workspaces/{id}/sample-data` · `/data` | Тестовые данные · очистка |
| `GET` `POST` | `/api/v1/accounts` | Клиенты пространства |
| `POST` | `/api/v1/transactions` | Приём операции (`X-API-Key` или JWT; 202, идемпотентно; `?wait=true` — сразу с риском) |
| `POST` | `/api/v1/transactions/import` | Импорт CSV с отчётом по строкам; шаблон — `GET …/import/template` |
| `GET` | `/api/v1/transactions` | Последние операции, фильтр `min_score` |
| `GET` | `/api/v1/alerts` | Кейсы: `status`, `severity`, `q`, пагинация, счётчики |
| `GET` | `/api/v1/alerts/{id}` | Кейс + субъект + операции + граф связей + журнал |
| `PATCH` | `/api/v1/alerts/{id}` | Статус/исполнитель с проверкой переходов и аудитом |
| `POST` | `/api/v1/alerts/{id}/notes` | Комментарий аналитика |
| `GET` | `/api/v1/stats` | KPI, ряды по минутам, разрезы |
| `POST` | `/api/v1/analyst/chat` | Ответ AI-аналитика (SSE: `meta` → `delta`… → `done`) |
| `GET` | `/api/v1/knowledge/search` | Поиск по базе знаний |
| `WS` | `/api/v1/ws/transactions` | Снимок + поток операций, ping/pong |
| `GET` | `/api/v1/events` | SSE: `alert.created`, `alert.updated` |
| `GET` | `/api/v1/health/ready` | Готовность: БД и Redis |

Все эндпоинты данных работают в контексте пространства: заголовок `X-Workspace-Id` + `Authorization: Bearer <JWT>`
(для WebSocket и SSE — query-параметры `workspace` и `token`), либо `X-API-Key`. Без них — публичное демо.

## Структура

```
backend/
  app/
    api/routes/     REST, WebSocket, SSE
    services/       транзакции, алерты, статистика, правила риска, генератор данных
    ml/             IsolationForest
    ai/             RAG: retriever, провайдеры LLM, база знаний
    realtime/       шина событий (Redis / in-memory)
    worker/         Celery: скоринг, периодические задачи
  alembic/          миграции
  tests/
frontend/
  src/
    api/            типизированный клиент и хуки TanStack Query
    live/           WebSocket-провайдер, внешний store, SSE
    components/     дизайн-система: контролы, sheet, графики, граф связей, ⌘K
    pages/          Обзор, Live, Алерты, AI-аналитик, Настройки
    styles/         токены HIG (цвета, материалы, типографика), компоненты
```

## Соответствие вакансиям

**Frontend:** HTML/CSS/JS и TypeScript · React · адаптивная вёрстка (sidebar ↔ tab bar, sheet) ·
REST API · WebSocket и SSE · интерфейс для LLM-сервиса со стримингом · тесты frontend ·
Docker и CI/CD · Git.

**Backend:** Python · FastAPI · аутентификация (scrypt, JWT, API-ключи) и мульти-тенантность · PostgreSQL и SQL (агрегации, индексы, миграции Alembic с переносом данных) ·
REST API и интеграция с внешней системой · Docker · Linux-контейнеры · Celery и Redis ·
WebSocket · AI/LLM (RAG, локальные модели через Ollama) · ML (IsolationForest) ·
GitHub Actions и GitLab CI.
