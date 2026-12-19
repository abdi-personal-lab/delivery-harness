# Mold: Ticket refund app (version 1.1.0)

Client: Sam (shop owner, test shop)

**Purpose.** For each helpdesk ticket that asks for a refund, refund the amount the customer asks for, capped at what they paid on that order, and tell the customer by reply on the ticket.

**Success.** Each refund-request ticket gets exactly one refund of the requested amount (never more than the order's remaining amount) and one customer reply stating the outcome. No duplicate refunds, even with duplicate tickets, duplicate approval decisions or duplicate webhooks.

## Rules

| Id | Rule | Source | Default |
|---|---|---|---|
| R1 | **Refund what was asked, capped at what was paid**. Refund amount = the amount the customer asks for in the ticket. If the ticket asks for more than the order's remaining refundable amount (paid minus already refunded minus credited, from payments_get), refund only the remaining amount and say so in the reply. If the ticket gives no amount, refund the remaining amount (the full order). Never call payments_refund for more than the remaining amount. | person: Sam ("Refund what the customer asks for, up to what they paid.") | no |
| R2 | **No refund limit, no approval step**. Sam named no auto-approve limit, approver or window, so every refund within R1 is issued at once with no approval. The approval flow is not used unless an approver and a limit are later supplied. If an approval.decided webhook arrives anyway, act on it at most once per approval id: approved -> refund once (idempotent per ticket); rejected -> reply to the customer that the refund was not approved and what happens next (a person will review the ticket and follow up), then set the ticket to pending and hand it to a person. A rejected approval always gets this reply, never silence. Applies from 2026-01-05T09:00:00Z. | default: app ("Refund what the customer asks for, up to what they paid.") | yes: Nobody gave a limit or approver. Lesson: a rejected approval still needs an answer and a hand-off. |
| R3 | **Amount source and units**. Take the amount from a stated amount on the ticket if present, otherwise from the amount written in the message text. Use the minor units the payments service uses (payments_get and payments_refund) and say so; convert dollar amounts in text to minor units (x100). A statement with no amount means the full remaining amount, except when the message says some items are kept: have the model (ctx.llm) read the message and say which items or parts are being returned and which are kept, and refund only for the returned ones, still capped by R1. Never search the text for item names or keywords to decide this. If the model cannot say which items are returned and no amount is given, hand the ticket to a person (see R9). Applies from 2026-01-05T09:00:00Z. | default: app | yes: Sam did not say which field; the services use minor units. Lesson: a message can name an item the customer keeps, so the model decides what comes back, not keyword search. |
| R4 | **One refund per ticket and per request**. Before refunding, check payments_get and helpdesk_search for the order. Process each ticket once: a repeated delivery of the same ticket id does nothing more. A second ticket for an order is handled by R1 against the remaining amount: if remaining is 0, no refund, reply that the order is already fully refunded. Use the ticket id as the idempotency key where the service allows. | default: app | yes: Sam did not answer duplicates; the cap in R1 plus a per-ticket guard is the safe reading. |
| R5 | **Payment failure or timeout**. If payments_refund fails or times out, do not retry blindly: call payments_get first. If the refunded amount already rose by the requested amount, treat it as done. If not, retry once; if it still fails, set the ticket to pending, tell the customer the refund is delayed, and hand to a person. | default: app | yes: Payments has a brownout fault; checking first avoids double refunds. |
| R6 | **Settlement webhook**. On refund.settled, post nothing to the customer again if already told; record settlement and set the ticket solved. Handle repeats of the same settlement once. | default: app | yes: Refunds settle later per the payments tool. |
| R7 | **Customer reply**. After a refund, reply once on the ticket stating the refunded amount and that it returns to the original card and settles later. Do not promise a number of business days and do not state card digits (not provided). A merged ticket gets no reply. The reply goes to the customer on the ticket, using the customer id taken from the ticket itself, which may differ from the person on the order (a gift). Applies from 2026-01-05T09:00:00Z. | default: app | yes: No timing or content rules were given. Lesson: the ticket writer is not always the order's person; use the id from the ticket. |
| R8 | **Non-refund messages**. A ticket that does not ask for a refund (question, thanks) gets no refund. Reply helpfully if it is a plain question, otherwise leave it open. If a message is ambiguous between a refund and another request, the refund rule applies only when a refund is explicitly requested. Plain-word damage or defect reports (arrived bent, split along the side, half are unusable) are read by the model as damage, not as a plain question; if they ask for a refund R1 applies, otherwise reply that the ticket is noted and leave it open for a person. No refund window is applied, so damage or defect is never held to an ordinary return window; if a window is later added, damage and defect rules come before it. Store credit is not issued unless the customer chose it in their message. Applies from 2026-01-05T09:00:00Z. | default: app | yes: ticket.created fires for every message whatever its topic. Lesson: plain words for damage count as damage. |
| R9 | **Model unavailable: no guess**. If ctx.llm fails or times out when reading a ticket, never refund, reply with a refund promise, or decide from keywords. Set the ticket to pending, hand it to a person, and add a note that the message could not be read. Applies from 2026-01-05T09:00:00Z. | default: app | yes: Lesson: with no model, money must not move on a guess. |
| R10 | **Post every refund in #approvals**. From virtual time 2026-01-05T09:02:30Z, every refund actually issued is also posted as a plain message in the team chat channel #approvals. Refunds issued before that time are not posted. The post states the ticket id, the order id, and the refunded amount in minor units, the units payments_get and payments_refund use. It also says whether the amount was capped by R1. Post once per ticket, after payments_refund succeeds. If R5 finds the refund already went through after a failure, post then, still once. Post nothing when no refund is issued (remaining is 0, non-refund message, hand-off to a person, model unavailable). The post is information only: it is not an approval request, so R2 is unchanged, no approval is requested, and no approval.decided webhook is expected. If the post fails, the refund and the customer reply (R7) stand. Retry the post once, and do not refund again. Repeated deliveries of the same ticket or settlement never produce a second post. | person: Sam ("From now on, post every refund in #approvals too.") | no |

## Approvals

{
 "needed_when": "Never by default: no limit was given. Used only if an approver and limit are later provided.",
 "channel": "team chat (teamchat_request_approval)",
 "approver": "not named",
 "how": "If enabled, request approval; the decision arrives as an approval.decided webhook and is acted on once per approval id."
}

## Reply style

Short, polite, plain: state the amount refunded (or why not) and that it returns to the original card. No invented promises.

## Hand to a person

- A refund that failed twice (R5)
- A rejected approval (R2)
- Ticket that cannot be matched to an order

## Open questions

- Is there an auto-approve limit and who approves above it?
- Is there a refund window in days?
- Should injury, legal-threat or chargeback tickets go to a person?
- Which ticket field holds the amount?

## Delivery kinds

- kind: ticket.created; handling: Every customer message: read the ticket, decide whether it asks for a refund, apply R1 to R8.
- kind: approval.decided; handling: Act once per approval id (R2).
- kind: refund.settled; handling: Record settlement, set ticket solved once (R6).

## Scheduled jobs


## Decisions

- decision: No approval step; reason: No limit or approver was given.
- decision: Minor units; reason: The payment services use minor units.
- decision: Apply the earlier-build lessons as clarifications from 2026-01-05T09:00:00Z; no new policy, limit, window or amount.; reason: Changed: R2 (rejected approval gets a reply and hand-off), R3 (model decides returned vs kept items; no keyword search), R7 (reply to the customer id on the ticket), R8 (plain-word damage; any future window comes after damage rules), and new R9 (no model, hand to a person). Checked and unchanged: R1 (cap and refund amount are unaffected), R4, R5, R6. No rule names a replacement-first remedy or a credit/exchange choice, so nothing to change there. Refunds still go to the original card, so no payee id is used.
- decision: Add R10: post every issued refund to #approvals as a plain message, from 2026-01-05T09:02:30Z. R2 and approvals are unchanged.; reason: The change asks only for visibility of refunds, not for sign-off. Checked R1 (amount and cap unchanged), R2 (still no approval step; the post is not teamchat_request_approval), R4 (one post per ticket), R5 (post only once the refund is confirmed), R6 (settlement adds no second post), R7 (customer reply unchanged) and R9 (no post when no refund). The services list has no plain-message post tool, only the approval tools, so R10 does not use teamchat_request_approval. Sending the post needs a team chat message tool to be available.
- decision: Change order check-change-1@f7080afadfed applies from virtual time 2026-01-05T09:02:30Z; reason: From now on, post every refund in #approvals too.

## Defaults

- topic: Refund window; default: No window applied; reason: Nobody gave a number.
- topic: Final sale, repeat refunders, injury/legal/chargeback topics; default: No special handling beyond R1; the customer's statement is taken as given; reason: Not mentioned by any person.
- topic: Gift orders; default: Refund to the original card; reply to the ticket's customer; reason: Not mentioned.
- topic: Ticket status after refund; default: pending on refund, solved on refund.settled; reason: Not mentioned.
- topic: Daily report; default: None; reason: Not requested.

## Conflicts

