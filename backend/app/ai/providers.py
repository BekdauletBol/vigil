"""LLM providers behind one streaming interface.

- AnthropicProvider — Claude via the official SDK (cloud).
- OllamaProvider    — any local model served by Ollama (on-prem, no data leaves the network).
- MockProvider      — deterministic offline analyst, so the demo works without keys.
"""

import asyncio
import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

import httpx

from app.core.config import Settings


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def stream(self, system: str, messages: list[dict], *, context: dict) -> AsyncIterator[str]:
        """Yield response text fragments as they are generated."""


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str) -> None:
        from anthropic import AsyncAnthropic

        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model

    async def stream(
        self, system: str, messages: list[dict], *, context: dict
    ) -> AsyncIterator[str]:
        async with self._client.beta.messages.stream(
            model=self._model,
            max_tokens=16000,
            system=system,
            messages=messages,
            output_config={"effort": "low"},
            # On a safety decline the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = await stream.get_final_message()
            if final.stop_reason == "refusal":
                yield "\n\n_Модель отклонила запрос. Переформулируйте вопрос._"


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, url: str, model: str) -> None:
        self._url = url.rstrip("/")
        self._model = model

    async def stream(
        self, system: str, messages: list[dict], *, context: dict
    ) -> AsyncIterator[str]:
        payload = {
            "model": self._model,
            "stream": True,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        async with (
            httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5)) as client,
            client.stream("POST", f"{self._url}/api/chat", json=payload) as r,
        ):
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                if text := chunk.get("message", {}).get("content"):
                    yield text
                if chunk.get("done"):
                    break


class MockProvider(LLMProvider):
    """Template-based analyst that streams a structured report token by token."""

    name = "mock"

    def __init__(self, delay: float = 0.012) -> None:
        self._delay = delay

    async def stream(
        self, system: str, messages: list[dict], *, context: dict
    ) -> AsyncIterator[str]:
        # The last message may carry the RAG preamble; answer the user's own words.
        text = self._compose(context.get("question", messages[-1]["content"]), context)
        for token in re.findall(r"\S+\s*|\n", text):
            yield token
            if self._delay:
                await asyncio.sleep(self._delay)

    @staticmethod
    def _compose(question: str, ctx: dict) -> str:
        if ctx.get("scheme"):
            return _scheme_report(ctx["scheme"], ctx.get("sources", []), ctx.get("lang", "ru"))
        if ctx.get("lang") == "en":
            return _compose_en(question, ctx)
        alert = ctx.get("alert")
        sources = ctx.get("sources", [])
        refs = ", ".join(f"[{i + 1}]" for i in range(len(sources))) or "—"

        if not alert:
            lines = ["**Ответ на основе базы знаний**", ""]
            for i, s in enumerate(sources, 1):
                lines.append(
                    f"- **{s['doc']} — {s['section']}** [{i}]: {_first_sentence(s['text'])}"
                )
            if not sources:
                lines.append("В базе знаний не нашлось подходящих материалов. Уточните вопрос.")
            lines += [
                "",
                "_Офлайн-режим: подключите Claude или локальную модель через Ollama "
                "для свободного диалога._",
            ]
            return "\n".join(lines)

        tx = alert["transaction"]
        flags = alert["flags"]
        counterparties = [n for n in alert.get("graph_nodes", []) if n["role"] == "counterparty"]
        verdict = (
            "эскалировать кейс и подготовить сообщение о подозрительной операции"
            if alert["score"] >= 85
            else "взять кейс в работу и запросить у клиента документы-основания"
        )
        lines = [
            f"## Заключение по кейсу #{alert['id']}",
            "",
            f"**Резюме.** {alert['account']['name']} ({alert['account']['bank']}) провёл операцию "
            f"на **{_kzt(tx['amount'])}** через канал «{CHANNELS_RU.get(tx['channel'], tx['channel'])}», получатель — "
            f"{tx['receiver']['name']} ({tx['receiver']['country']}). "
            f"Итоговый риск — **{alert['score']}/100**, уровень «{SEVERITY_RU.get(alert['severity'], alert['severity'])}».",
            "",
            "## Выявленные признаки",
        ]
        lines += [f"- **{f['title']}** (вес {f['weight']})" for f in flags]
        lines += [
            "",
            "## Анализ связей",
            f"За 7 дней у субъекта {len(counterparties)} значимых контрагентов. "
            + (
                "Крупнейшие: " + ", ".join(n["label"] for n in counterparties[:3]) + "."
                if counterparties
                else "Связей за период немного."
            ),
            "",
            "## Типология",
            f"Наиболее вероятная типология — «{alert['typology']}». "
            f"Сопоставлено с материалами базы знаний {refs}.",
            "",
            "## Рекомендация",
            f"Рекомендую {verdict}. Решение остаётся за аналитиком.",
        ]
        if question and not question.startswith("Сформируй заключение"):
            lines += [
                "",
                f"_По вопросу «{question[:120]}»: в офлайн-режиме доступен только "
                "шаблонный анализ. Подключите LLM для развёрнутого ответа._",
            ]
        return "\n".join(lines)


def _compose_en(question: str, ctx: dict) -> str:
    alert = ctx.get("alert")
    sources = ctx.get("sources", [])
    refs = ", ".join(f"[{i + 1}]" for i in range(len(sources))) or "—"
    if not alert:
        lines = ["**Answer from the knowledge base**", ""]
        lines += [
            f"- **{s['doc']} — {s['section']}** [{i}]: {_first_sentence(s['text'])}"
            for i, s in enumerate(sources, 1)
        ]
        if not sources:
            lines.append("Nothing relevant in the knowledge base. Try rephrasing the question.")
        lines += ["", "_Offline mode: connect Claude or a local Ollama model for free-form chat._"]
        return "\n".join(lines)

    tx = alert["transaction"]
    counterparties = [n for n in alert.get("graph_nodes", []) if n["role"] == "counterparty"]
    verdict = (
        "escalate the case and prepare a suspicious transaction report"
        if alert["score"] >= 85
        else "start investigating and request supporting documents from the client"
    )
    lines = [
        f"## Conclusion for case #{alert['id']}",
        "",
        f"**Summary.** {alert['account']['name']} ({alert['account']['bank']}) sent "
        f"**{_kzt(tx['amount'])}** via {tx['channel']} to {tx['receiver']['name']} "
        f"({tx['receiver']['country']}). Total risk **{alert['score']}/100**, level {alert['severity']}.",
        "",
        "## Red flags",
        *[f"- **{f['code']}** (weight {f['weight']})" for f in alert["flags"]],
        "",
        "## Link analysis",
        f"The subject had {len(counterparties)} significant counterparties over 7 days.",
        "",
        "## Typology",
        f"Matched against the knowledge base {refs}.",
        "",
        "## Recommendation",
        f"I recommend to {verdict}. The decision stays with the analyst.",
    ]
    if question and not question.startswith(("Draft a conclusion", "Сформируй заключение")):
        lines += [
            "",
            f"_On “{question[:120]}”: offline mode only gives a template analysis. "
            "Connect an LLM for a full answer._",
        ]
    return "\n".join(lines)


_SCHEME_TEXT = {
    "en": {
        "cycle": (
            "Round-tripping ring",
            "Money left **{origin}** and came back to it through {hops} hops in {span} h, "
            "keeping {kept}% of the amount: {sent} out, {returned} back.",
            "a ring with no economic purpose creates artificial turnover; funds come back "
            "looking like revenue or a loan",
        ),
        "layering": (
            "Layering chain",
            "{entered} passed through {hops} hops in {span} h; the longest stop on any account "
            "was {gap} h and {kept}% reached the exit ({exited}).",
            "each company forwarded almost everything it received within hours, which separates "
            "the money from its source",
        ),
        "fan_in_out": (
            "Money mule (fan-in / fan-out)",
            "**{collector}** collected {inflow} from {senders} senders in {collect} h, then sent "
            "{out_pct}% of it ({outflow}) to {recipients} recipient(s) {delay} h later.",
            "a collector account gathers many small payments and moves them out at once, which "
            "is how proceeds of fraud are typically cashed out",
        ),
        "steps": "## Money path",
        "why": "## Why it matters",
        "hidden": "Per-transaction rules flagged {flagged} of {total} payments: one at a time "
        "they look ordinary. Only the network view shows the pattern.",
        "next": "## Next steps",
        "todo": [
            "Request supporting documents (contracts, invoices) for every hop.",
            "Check shared owners, directors, addresses and devices across the accounts.",
            "Look for earlier schemes with the same participants.",
        ],
        "decide": "Recommendation: {verdict}. The decision stays with the analyst.",
        "verdict_hi": "escalate and consider a suspicious transaction report on all participants",
        "verdict_lo": "start investigating and request documents before deciding",
        "refs": "Matched against the knowledge base {refs}.",
    },
    "ru": {
        "cycle": (
            "Круговой перевод",
            "Деньги вышли со счёта **{origin}** и вернулись на него через {hops} звена за {span} ч, "
            "сохранив {kept}% суммы: ушло {sent}, вернулось {returned}.",
            "кольцо без экономического смысла создаёт искусственный оборот: средства "
            "возвращаются под видом выручки или займа",
        ),
        "layering": (
            "Цепочка быстрого транзита",
            "{entered} прошли через {hops} звена за {span} ч; дольше всего деньги задержались на "
            "счёте на {gap} ч, до выхода дошло {kept}% ({exited}).",
            "каждая компания переслала дальше почти всё полученное за часы, это отрывает деньги "
            "от источника",
        ),
        "fan_in_out": (
            "Сборщик средств (fan-in / fan-out)",
            "**{collector}** собрал {inflow} от {senders} отправителей за {collect} ч и через "
            "{delay} ч вывел {out_pct}% ({outflow}) на {recipients} счёт(а).",
            "счёт-сборщик собирает много мелких платежей и выводит их разом, так обычно "
            "обналичивают доходы от мошенничества",
        ),
        "steps": "## Путь денег",
        "why": "## Почему это важно",
        "hidden": "Правила по отдельным операциям отметили {flagged} из {total} платежей: по "
        "одному они выглядят обычными. Схему видно только в графе связей.",
        "next": "## Следующие шаги",
        "todo": [
            "Запросить документы-основания (договоры, счета) по каждому звену.",
            "Проверить общих владельцев, директоров, адреса и устройства участников.",
            "Поискать прошлые схемы с теми же участниками.",
        ],
        "decide": "Рекомендация: {verdict}. Решение остаётся за аналитиком.",
        "verdict_hi": "эскалировать кейс и рассмотреть сообщение о подозрительной операции "
        "по всем участникам",
        "verdict_lo": "взять кейс в работу и запросить документы до решения",
        "refs": "Сопоставлено с материалами базы знаний {refs}.",
    },
}


def _scheme_report(scheme: dict, sources: list[dict], lang: str) -> str:
    T = _SCHEME_TEXT["en" if lang == "en" else "ru"]
    title, story, why = T[scheme["kind"]]
    f = scheme["facts"]
    names = {a["id"]: a["name"] for a in scheme["accounts"]}
    hops = scheme["hops"]
    values = {
        "origin": names.get(scheme["accounts"][0]["id"], "?") if scheme["accounts"] else "?",
        "collector": names.get(f.get("collector", ""), "?"),
        "hops": f.get("hops", len(hops)),
        "span": f.get("span_hours", "?"),
        "gap": f.get("max_gap_hours", "?"),
        "kept": f.get("kept_pct", "?"),
        "senders": f.get("senders", "?"),
        "recipients": f.get("recipients", "?"),
        "collect": f.get("collect_hours", "?"),
        "delay": f.get("exit_delay_hours", "?"),
        "out_pct": f.get("out_pct", "?"),
        **{
            k: _kzt(f[k])
            for k in ("sent", "returned", "entered", "exited", "inflow", "outflow")
            if k in f
        },
    }
    flagged = sum(1 for h in hops if h["risk_score"] >= 65)
    refs = ", ".join(f"[{i + 1}]" for i in range(len(sources))) or "—"
    verdict = T["verdict_hi"] if scheme["score"] >= 80 else T["verdict_lo"]
    lines = [
        f"## {title} · #{scheme['id']} · {scheme['score']}/100",
        "",
        story.format(**values),
        "",
        T["steps"],
        *[
            f"{i}. {h['sender']['name']} → {h['receiver']['name']}: **{_kzt(h['amount'])}** "
            f"({h['channel']}, {h['ts'][11:16]} UTC)"
            for i, h in enumerate(hops[:12], 1)
        ],
        "",
        T["why"],
        why[0].upper() + why[1:] + ". " + T["hidden"].format(flagged=flagged, total=len(hops)),
        T["refs"].format(refs=refs),
        "",
        T["next"],
        *[f"- {x}" for x in T["todo"]],
        "",
        T["decide"].format(verdict=verdict),
    ]
    return "\n".join(lines)


CHANNELS_RU = {
    "transfer": "перевод",
    "card": "карта",
    "cash": "наличные",
    "swift": "SWIFT",
    "p2p": "P2P",
    "crypto": "криптообменник",
}
SEVERITY_RU = {"low": "низкий", "medium": "средний", "high": "высокий", "critical": "критический"}


def _first_sentence(text: str) -> str:
    flat = " ".join(line.lstrip("- ").strip() for line in text.splitlines() if line.strip())
    return flat.split(". ")[0].rstrip(".") + "."


def _kzt(amount: float) -> str:
    return f"{amount:,.0f}".replace(",", " ") + " ₸"


def make_provider(settings: Settings) -> LLMProvider:
    kind = settings.llm_provider
    if kind == "auto":
        kind = "anthropic" if settings.anthropic_api_key else "mock"
    if kind == "anthropic":
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        return AnthropicProvider(settings.anthropic_api_key, settings.anthropic_model)
    if kind == "ollama":
        return OllamaProvider(settings.ollama_url, settings.ollama_model)
    return MockProvider()
