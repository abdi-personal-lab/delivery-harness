// Cap the output tokens a build agent may ask for in one call. OpenRouter refuses a call whose largest
// possible cost is above the key's balance, so an uncapped request fails long before the money runs out.
export default function (pi: any) {
  const cap = Number(process.env.MAX_OUTPUT_TOKENS ?? "24000");
  pi.on("before_provider_request", (event: any) => {
    const p = { ...event.payload };
    for (const k of ["max_tokens", "max_completion_tokens", "max_output_tokens"]) if (typeof p[k] === "number" && p[k] > cap) p[k] = cap;
    return p;
  });
}
