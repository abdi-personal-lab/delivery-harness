"""Discovery: ask the client's people what the request leaves out, then write the mold.

Two rounds of questions planned by a model from the request, the brief, the people's roles, the
policy pages and the tool list. Every question and answer goes to conversations/<product>/<order>.jsonl.
The mold marks each rule's source (a person's answer, a policy page, the request) and each default."""
import asyncio
import json
import re
import time
from pathlib import Path

from .llm import MODELS, chat
from .mcpc import McpClient, ToolError

ROOT = Path(__file__).resolve().parent.parent
CONV = ROOT / "conversations"
MAX_QUESTIONS = 60
ROUND1, ROUND2, ROUND3 = 26, 14, 14

PLAN_SYSTEM = """You plan discovery interviews for a software team that will build an app for a client.
People answer only what a question names; a vague question gets a vague answer. Ask each person about
what their role owns, with exact questions: numbers, limits, time zones, cut-offs, edge cases (exactly
at a limit, one day past a window, duplicates, partial returns, gifts, kits, final sale, defects,
injuries, legal threats, disputes, repeat customers), who approves what and where, reply style,
scheduled jobs and reports, what systems fail and how, and what must go to a person.
Check every policy page against the people: pages can be out of date, so ask the owner to confirm
each number on them. Each question is short (at most 160 characters), asks one thing, and names its topic in
plain words ("gift", "missing parts", "rejected approval"): a question that names two topics gets an
answer to only one of them.
Return JSON: {"questions": [{"persona_id": "...", "question": "...", "why": "..."}]}"""

CONFIRM_EXTRA = """

This is the confirmation round. List every rule on the policy pages and every need in the request
that NO person has confirmed in an answer above (an answer that repeats a different rule does not
confirm it). For each, ask its most likely owner one short question naming that single topic. Then, if
questions are left, ask what happens on the paths nobody covered (for example a rejected approval, an
out-of-stock exchange, a customer who declines an offer; for a rule with a choice, whether the app offers it and waits
or acts; which rule wins when an item is both damaged and returned in the window). If the tools include an approval request and
no answer so far names its limit and approver, ask each person in turn, briefly and by name of the topic ("approval limit")."""

MOLD_SYSTEM = """You write the mold: the versioned description an app is built from. Use only what the
request, the brief, the policy pages and the people's answers say. When a person contradicts a policy
page, the person who owns that topic wins; record the conflict. Where nobody said, choose a safe
default, mark it "default": true and give the reason. When a rule lets the customer pick (credit or an
exchange), the app offers it and waits; it never picks for them unless their message already chose. An order of remedies
(a replacement first) is not a choice: the app does the first remedy at once and goes on only when it is impossible or
declined. A worked example in the client's brief always wins over this paragraph. When the client's tools include an approval request and nobody gave a limit or an approver,
never conclude there is no approval step: money moves wait for approval (a marked default whose reason says the people
did not answer). When the order of a cap, a percentage and a fee is not stated,
take the order that pays less and mark it as a default. When two rules fit one message, say which wins. Do not
invent steps: apart from choices, the app asks a customer only for what a person or a page says to ask for; when a fact is not mentioned, the default is to take the
customer's statement as given and apply the rule it fits. Amounts: keep the unit the services use (say so).
Delivery kinds are fixed by the platform, never invented: "ticket.created" (every customer message, whatever it is
about), "schedule.<job>" (a job is due), and the webhooks "approval.decided" and "refund.settled". Use a different kind only if
the brief names it.
Return JSON with these keys:
{"product": str, "client": str, "version": "1.0.0", "purpose": str, "success": str,
 "rules": [{"id": "R1", "title": str, "rule": str (precise, testable, with numbers and edges),
            "source": {"type": "person"|"policy"|"request"|"default", "who": str, "quote": str},
            "default": bool, "reason": str}],
 "approvals": {"needed_when": str, "channel": str, "approver": str, "how": str},
 "hand_to_person": [str], "reply_style": str,
 "delivery_kinds": [{"kind": str, "handling": str}],
 "scheduled_jobs": [{"kind": str, "what": str, "when": str}],
 "services": [{"tool": str, "use": str}],
 "decisions": [{"decision": str, "reason": str}],
 "defaults": [{"topic": str, "default": str, "reason": str}],
 "conflicts": [{"topic": str, "page_says": str, "person_says": str, "chosen": str}],
 "open_questions": [str]}"""


class Discovery:
    def __init__(self, world: McpClient, order: dict, product_id: str, run_id: str):
        self.world, self.order, self.product_id, self.run_id = world, order, product_id, run_id
        self.order_id = order["order_id"]
        self.log_path = CONV / product_id / f"{self.order_id}.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.qa: list[dict] = []
        self.asked = 0

    def _log(self, row):
        with open(self.log_path, "a") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row}) + "\n")

    async def gather_context(self) -> dict:
        ctx = {"request": self.order.get("request_text"), "client": self.order.get("client_name")}
        try:
            ctx["view"] = await self.world.call("view")
        except ToolError as e:
            ctx["view"] = {"error": str(e)}
        tools = await self.world.list_tools()
        ctx["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        names = {t["name"] for t in ctx["tools"]}
        ctx["policies"] = []
        # A written brief the client published, when there is one: briefs/<client>.md
        brief = ROOT / "briefs" / (re.sub(r"[^a-z0-9]+", "-", (ctx["client"] or "").lower()).strip("-") + ".md")
        if brief.exists():
            ctx["brief"] = brief.read_text()
        if "policy_list" in names:
            try:
                listing = await self.world.call("policy_list")
                ctx["policies_index"] = listing
                ids = []
                for p in (listing.get("pages") or listing.get("policies") or listing.get("items") or []) if isinstance(listing, dict) else listing:
                    pid = p.get("id") or p.get("slug") or p.get("page_id") or p.get("name") if isinstance(p, dict) else p
                    if pid:
                        ids.append(pid)
                for pid in ids[:10]:
                    for key in ("page_id", "id", "slug"):
                        try:
                            ctx["policies"].append({"id": pid, "page": await self.world.call("policy_read", {key: pid})})
                            break
                        except ToolError:
                            continue
            except ToolError as e:
                ctx["policies_index"] = {"error": str(e)}
        self._log({"kind": "context", "view": ctx.get("view"), "policies": ctx["policies"],
                   "tools": [t["name"] for t in ctx["tools"]]})
        return ctx

    async def ask(self, persona_id: str, question: str, why: str, round_no: int) -> dict:
        if self.asked >= MAX_QUESTIONS - 4:
            return {}
        self.asked += 1
        try:
            r = await self.world.call("ask_person", {"persona_id": persona_id, "question": question[:500]})
            answer = (r.get("reply") or r.get("answer") or r.get("text") or json.dumps(r)) if isinstance(r, dict) else str(r)
        except ToolError as e:
            answer = f"(error: {e.message[:300]})"
        row = {"kind": "qa", "round": round_no, "persona_id": persona_id, "question": question, "why": why, "answer": answer}
        self.qa.append(row)
        self._log(row)
        return row

    async def interview(self, ctx: dict, round_no: int, limit: int, extra: str = "") -> None:
        brief = {k: ctx.get(k) for k in ("request", "client", "brief", "view", "policies")}
        msg = (f"Request and brief:\n{json.dumps(brief, indent=1)[:45000]}\n\nTools the app can use: "
               f"{', '.join(t['name'] for t in ctx['tools'])}\n\n")
        if self.qa:
            msg += "Answers so far:\n" + "\n".join(f"- {q['persona_id']}: Q: {q['question']}\n  A: {q['answer']}" for q in self.qa)
            msg += f"\n\nPlan up to {limit} follow-up questions: resolve contradictions, vague answers, missing numbers, and edges nobody covered. Do not repeat a question already answered."
        else:
            msg += f"Plan up to {limit} first-round questions across all the people."
        msg += extra
        plan = await chat([{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": msg}],
                          model=MODELS["planner"], product_id=self.product_id, stage=f"discovery:plan{round_no}",
                          order_id=self.order_id, run_id=self.run_id, max_tokens=6000)
        questions = (plan.get("questions") if isinstance(plan, dict) else plan) or []
        sem = asyncio.Semaphore(4)

        async def one(q):
            async with sem:
                return await self.ask(q.get("persona_id", ""), q.get("question", ""), q.get("why", ""), round_no)
        await asyncio.gather(*(one(q) for q in questions[:limit]))

    async def write_mold(self, ctx: dict, previous: dict | None = None, change_text: str = "") -> dict:
        msg = (f"Request:\n{ctx.get('request')}\n\nThe client's written brief, with worked examples (authoritative; every rule "
               f"must reproduce every example):\n{ctx.get('brief') or '(none)'}\n\nBrief (view):\n{json.dumps(ctx.get('view'), indent=1)[:12000]}\n\n"
               f"Policy pages:\n{json.dumps(ctx.get('policies'), indent=1)[:15000]}\n\n"
               f"Tools:\n{json.dumps([{'name': t['name'], 'description': t['description']} for t in ctx['tools']])[:8000]}\n\n"
               "Interview (persona, question, answer):\n" +
               "\n".join(f"- [{q['persona_id']}] Q: {q['question']}\n  A: {q['answer']}" for q in self.qa))
        if previous:
            msg = (f"The current mold (version {previous.get('version')}):\n{json.dumps(previous, indent=1)}\n\n"
                   f"A change order arrived from the client:\n{change_text}\n\n"
                   "Write the next version of the mold: bump the minor version, change only what the change order "
                   "and the new answers change, keep every other rule word for word, and add a decision that records "
                   "the change and when it applies (from the change order's virtual time onward unless it says otherwise).\n\n" + msg)
        mold = await chat([{"role": "system", "content": MOLD_SYSTEM}, {"role": "user", "content": msg}],
                          model=MODELS["planner"], product_id=self.product_id, stage="discovery:mold",
                          order_id=self.order_id, run_id=self.run_id, max_tokens=12000)
        if ctx.get("brief"):
            mold["client_brief"] = ctx["brief"]
        self._log({"kind": "mold", "version": mold.get("version"), "rules": len(mold.get("rules", []))})
        return mold


PATCH_SYSTEM = """You update a mold (an app's rules) for a change order. Return only what changes, as JSON:
{"rules": [full rule objects that change or are new, same shape as the current ones, keeping their ids],
 "approvals": the full new approvals object or null if unchanged,
 "decision": {"decision": str, "reason": str},
 "questions": [{"persona_id": str, "question": str, "why": str}]}
State new numbers exactly and in the services' units. Say from which virtual time the rule applies. Check every
current rule and default that mentions a number or condition the change touches. Ask a question (at most 3) only when the
change cannot be applied without the answer; normally leave the list empty."""


async def patch_mold(disc: "Discovery", current: dict, change_text: str, virtual_now: str) -> dict:
    """The next mold version from a change order: a small patch, so a change starts building within seconds."""
    async def ask_model(extra=""):
        return await chat([{"role": "system", "content": PATCH_SYSTEM}, {"role": "user", "content":
                           f"Current mold:\n{json.dumps(current)[:40000]}\n\nChange order at virtual time {virtual_now}:\n{change_text}{extra}"}],
                          model=MODELS["planner"], product_id=disc.product_id, stage="discovery:mold-patch",
                          order_id=disc.order_id, run_id=disc.run_id, max_tokens=6000)
    patch = await ask_model()
    questions = (patch.get("questions") or [])[:3]
    if questions:
        await asyncio.gather(*(disc.ask(q.get("persona_id", ""), q.get("question", ""), q.get("why", ""), 4) for q in questions))
        patch = await ask_model("\n\nAnswers:\n" + "\n".join(f"- {q['persona_id']}: {q['question']} -> {q['answer']}" for q in disc.qa))
    mold = json.loads(json.dumps(current))
    by_id = {r.get("id"): i for i, r in enumerate(mold.get("rules", []))}
    for r in patch.get("rules") or []:
        if r.get("id") in by_id:
            mold["rules"][by_id[r["id"]]] = r
        else:
            mold.setdefault("rules", []).append(r)
    if patch.get("approvals"):
        mold["approvals"] = patch["approvals"]
    if patch.get("decision"):
        mold.setdefault("decisions", []).append(patch["decision"])
    disc._log({"kind": "mold-patch", "rules": [r.get("id") for r in patch.get("rules") or []], "questions": len(questions)})
    return mold


def render_mold_md(m: dict) -> str:
    out = [f"# Mold: {m.get('product')} (version {m.get('version')})", "", f"Client: {m.get('client')}", "",
           f"**Purpose.** {m.get('purpose')}", "", f"**Success.** {m.get('success')}", "", "## Rules", "",
           "| Id | Rule | Source | Default |", "|---|---|---|---|"]
    for r in m.get("rules", []):
        s = r.get("source") or {}
        src = f"{s.get('type')}: {s.get('who', '')}" + (f" (\"{s.get('quote', '')[:120]}\")" if s.get("quote") else "")
        out.append(f"| {r.get('id')} | **{r.get('title', '')}**. {r.get('rule', '')} | {src} | "
                   f"{'yes: ' + r.get('reason', '') if r.get('default') else 'no'} |")
    for key, title in (("approvals", "Approvals"), ("reply_style", "Reply style")):
        out += ["", f"## {title}", "", json.dumps(m.get(key), indent=1) if isinstance(m.get(key), dict) else str(m.get(key))]
    for key, title in (("hand_to_person", "Hand to a person"), ("open_questions", "Open questions")):
        out += ["", f"## {title}", ""] + [f"- {x}" for x in m.get(key) or []]
    for key, title in (("delivery_kinds", "Delivery kinds"), ("scheduled_jobs", "Scheduled jobs"),
                       ("decisions", "Decisions"), ("defaults", "Defaults"), ("conflicts", "Conflicts")):
        out += ["", f"## {title}", ""] + [f"- " + "; ".join(f"{k}: {v}" for k, v in x.items()) for x in m.get(key) or []]
    if m.get("client_brief"):
        out += ["", "## The client's brief (its examples must come out exactly)", "", m["client_brief"]]
    return "\n".join(out) + "\n"
