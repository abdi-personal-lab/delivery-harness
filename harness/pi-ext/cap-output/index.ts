// Two spending guards for build agents on OpenRouter.
// 1. Cap the output tokens one call may ask for: OpenRouter refuses a call whose largest possible cost
//    is above the key's balance.
// 2. When the balance is nearly gone, finish the job on a much cheaper model, so the build still ends and
//    the live app, which shares the key, can still read its tickets.
const CHEAP = "anthropic/claude-haiku-5.5"; // same message format as Sonnet, a twentieth of the price
export default function (pi: any) {
  const cap = Number(process.env.MAX_OUTPUT_TOKENS ?? "8000");
  const reserve = Number(process.env.RESERVE_USD ?? "0.30");
  let cheap = false;
  pi.on("before_provider_request", async (event: any, ctx: any) => {
    const p = { ...event.payload };
    for (const k of ["max_tokens", "max_completion_tokens", "max_output_tokens"]) if (typeof p[k] === "number" && p[k] > cap) p[k] = cap;
    if (ctx?.model?.provider !== "openrouter") return p;
    if (!cheap) {
      try {
        const r = await fetch("https://openrouter.ai/api/v1/key", { headers: { Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}` }, signal: AbortSignal.timeout(4000) });
        const left = (await r.json())?.data?.limit_remaining;
        cheap = typeof left === "number" && left < reserve;
      } catch { /* keep the chosen model when the balance cannot be read */ }
    }
    if (cheap) { p.model = CHEAP; delete p.provider; }
    return p;
  });
}
