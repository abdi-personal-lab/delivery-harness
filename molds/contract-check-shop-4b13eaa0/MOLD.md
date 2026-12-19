# Mold: Ticket refund app (version 1.1.0)

Client: Sam (shop owner, test shop)

**Purpose.** For each helpdesk ticket that asks for a refund, refund the amount the customer asks for, capped at what they paid on that order, and tell the customer by reply on the ticket.

**Success.** Each refund-request ticket gets exactly one refund of the requested amount (never more than the order's remaining amount) and one customer reply stating the outcome. No duplicate refunds, even with duplicate tickets, duplicate approval decisions or duplicate webhooks.

## Rules

| Id | Rule | Source | Default |
|---|---|---|---|
| R1 | **Refund what was asked, capped at what was paid**. Refund amount = the amount the customer asks for in the ticket. If the ticket asks for more than the order's remaining refundable amount (paid minus already refunded minus credited, from payments_get), refund only the remaining amount and say so in the reply. If the ticket gives no amount, refund the remaining amount (the full order). Never call payments_refund for more than the remaining amount. | person: Sam ("Refund what the customer asks for, up to what they paid.") | no |
| R2 | **No refund limit, no approval step**. Sam named no auto-approve limit, approver or window, so every refund within R1 is issued at once with no approval. The approval flow is not used unless an approver and a limit are later supplied. The #approvals notice required by R9 is only a notice: it is not an approval request, nothing waits on it, and it does not use teamchat_request_approval. If an approval.decided webhook arrives anyway, act on it at most once per approval id: approved -> refund once (idempotent per ticket, and R9 applies to that refund), rejected -> tell the customer it was not approved and set the ticket to pending for a person. | default: app ("Refund what the customer asks for, up to what they paid.") | yes: Nobody gave a limit or approver; Sam's answer says to refund up to what was paid. Clarified so the new #approvals notice (R9) is not mistaken for an approval step. |
| R3 | **Amount source and units**. Take the amount from a stated amount on the ticket if present, otherwise from the amount written in the message text. Use the minor units the payments service uses (payments_get and payments_refund) and say so; convert dollar amounts in text to minor units (x100). A statement with no amount means the full remaining amount. | default: app | yes: Sam did not say which field; the services use minor units. |
| R4 | **One refund per ticket and per request**. Before refunding, check payments_get and helpdesk_search for the order. Process each ticket once: a repeated delivery of the same ticket id does nothing more. A second ticket for an order is handled by R1 against the remaining amount: if remaining is 0, no refund, reply that the order is already fully refunded. Use the ticket id as the idempotency key where the service allows. | default: app | yes: Sam did not answer duplicates; the cap in R1 plus a per-ticket guard is the safe reading. |
| R5 | **Payment failure or timeout**. If payments_refund fails or times out, do not retry blindly: call payments_get first. If the refunded amount already rose by the requested amount, treat it as done. If not, retry once; if it still fails, set the ticket to pending, tell the customer the refund is delayed, and hand to a person. | default: app | yes: Payments has a brownout fault; checking first avoids double refunds. |
| R6 | **Settlement webhook**. On refund.settled, post nothing to the customer again if already told; record settlement and set the ticket solved. Handle repeats of the same settlement once. | default: app | yes: Refunds settle later per the payments tool. |
| R7 | **Customer reply**. After a refund, reply once on the ticket stating the refunded amount and that it returns to the original card and settles later. Do not promise a number of business days and do not state card digits (not provided). A merged ticket gets no reply. | default: app | yes: No timing or content rules were given. |
| R8 | **Non-refund messages**. A ticket that does not ask for a refund (question, thanks) gets no refund. Reply helpfully if it is a plain question, otherwise leave it open. If a message is ambiguous between a refund and another request, the refund rule applies only when a refund is explicitly requested. Store credit is not issued unless the customer chose it in their message. | default: app | yes: ticket.created fires for every message whatever its topic. |
| R9 | **Post every refund in #approvals**. From virtual time 2026-01-05T09:02:30Z, every refund that payments_refund actually issues is also posted as one short message in the #approvals team chat channel, in addition to the customer reply (R7). The message states the ticket id, order id, refunded amount in minor units (as used by payments_get and payments_refund) and the remaining refundable amount after the refund. If R1 capped the amount, it states the capped amount actually refunded. Post once per refund, after the refund is confirmed: not on a repeated delivery of the same ticket, not when no refund is made (remaining 0, non-refund message, rejected approval), and not when a failed refund is still unconfirmed (R5). If R5 later confirms the refund, post then, once. refund.settled does not trigger a new post (R6). Refunds issued before 2026-01-05T09:02:30Z are not posted retroactively. This is a notice only: use a plain message post, never teamchat_request_approval, so no approval request or approval.decided webhook is created (R2). If the #approvals post fails, do not undo or retry the refund and do not hold the customer reply. Retry the post once, and if it still fails, leave the ticket as it is and do not block it. | person: Sam ("From now on, post every refund in #approvals too.") | no |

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
- decision: Post every issued refund in #approvals as a notice only, from 2026-01-05T09:02:30Z; reason: The change asks for visibility in #approvals, not for approval. The existing no-approval rule stays, so R9 is added as a one-way notice with once-per-refund posting, and R2 is clarified. No earlier refunds are backfilled.
- decision: Change order check-change-1@755f4b13eaa0 applies from virtual time 2026-01-05T09:02:30Z; reason: From now on, post every refund in #approvals too.

## Defaults

- topic: Refund window; default: No window applied; reason: Nobody gave a number.
- topic: Final sale, repeat refunders, injury/legal/chargeback topics; default: No special handling beyond R1; the customer's statement is taken as given; reason: Not mentioned by any person.
- topic: Gift orders; default: Refund to the original card; reply to the ticket's customer; reason: Not mentioned.
- topic: Ticket status after refund; default: pending on refund, solved on refund.settled; reason: Not mentioned.
- topic: Daily report; default: None; reason: Not requested.

## Conflicts

