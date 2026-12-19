# Mold: Ticket refund app (version 1.1.0)

Client: Sam's test shop (shop owner: Sam)

**Purpose.** Read each helpdesk refund ticket, refund the amount the ticket asks for (never more than the customer paid or what remains on the order), and tell the customer on the ticket.

**Success.** Each refund ticket gets at most one refund, for the requested amount capped at the remaining amount. The customer gets one reply stating the outcome. No order is ever refunded above what was paid. Anything the app cannot decide goes to a person rather than being guessed.

## Rules

| Id | Rule | Source | Default |
|---|---|---|---|
| R1 | **Refund what the ticket asks for, up to what was paid**. Refund amount = the amount the customer asks for on the ticket, taken as stated. Cap it at the order's remaining amount from payments_get (paid minus refunded minus credited). If the request is at or below the cap, refund exactly the request. If it is above the cap, refund exactly the cap and say so in the reply. A request equal to the cap is refunded in full. Do not ask the customer for any extra proof or detail. | person: Sam (shop owner) ("Refund what the customer asks for, up to what they paid.") | no |
| R2 | **Amounts are in minor units**. All amounts passed to or read from payments_get, payments_refund and approvals are in minor units, the unit the payment service uses. Convert a customer's dollar figure to minor units (for example $12.50 becomes 1250) before calling. Show dollars to the customer in the reply. | request: Run instructions ("Amounts: keep the unit the services use") | yes: payments_get documents minor units. No person gave a different unit. |
| R3 | **Earlier partial refunds lower the cap**. The cap is the remaining amount, not the original paid amount. A later ticket on a partly refunded order can get at most the remaining amount. If the remaining amount is 0, issue no refund, reply that the order has already been fully refunded, and do not call payments_refund. | person: Sam (shop owner) ("Refund what the customer asks for, up to what they paid.") | yes: Sam gave no separate answer for partly refunded orders. The 'up to what they paid' cap combined with the payment service's exceeds_remaining refusal implies the remaining amount. |
| R4 | **One refund per ticket, no double refunds**. Use the ticket id as the idempotency key. If a ticket already has a recorded refund or a reply from this app, do nothing more on it. If the same delivery (same request or event id) arrives twice, act once. This includes the #approvals post (R12): at most one post per refund, and none for a repeated delivery. A second ticket for the same order is handled by R3, so the total can never exceed the paid amount. A ticket that was merged into another is never replied to (ticket_merged); answer on the surviving ticket. | default: Run instructions ("the same request id twice") | yes: Sam was not asked or did not answer. The contract check sends the same request id twice, and a duplicate must not refund twice. The change order adds a post per refund, so a duplicate must not post twice either. |
| R5 | **Payment failure or timeout: check before retrying**. If payments_refund fails or times out, call payments_get first. If the refunded amount already includes this refund, treat it as done. If not, retry once, using the same ticket-based key. If it is still unclear or failing, hand the ticket to a person, set it to pending, and tell the customer the refund is being looked at and has not been issued yet. Never tell the customer a refund was issued until payments confirms it. | default: Run instructions ("Payments ... faults: brownout") | yes: Sam did not answer. The Payments component can brown out, and a blind retry could refund twice. |
| R6 | **Approvals only if a threshold exists**. No dollar limit was given, so the app does not hold refunds that are within R1 for approval. If Sam later sets a limit, a refund strictly above it goes through teamchat_request_approval and waits for the approval.decided webhook. Each approval id is acted on once. If two decisions for the same approval differ, the first recorded one wins and a person is told. A rejected approval means no refund, a polite reply, and the ticket goes to a person. The #approvals post required by R12 is a notice only and never counts as an approval request or decision. It does not remove the need for an approval if a limit is set later. | default: Run instructions ("Where nobody said, choose a safe default") | yes: Sam answered the limit, approver and rejection questions only with the R1 statement. Team chat can send duplicate decisions, so de-duplication is built in. Clarified that the new #approvals post is not an approval. |
| R7 | **Store credit is not a refund**. Never use payments_issue_credit in place of a refund. Refunds go to the card the order was paid with through payments_refund. | policy: Tool description ("Give store credit against an order (never cash; needs review).") | yes: Nobody asked for store credit. The ticket asks for a refund. |
| R8 | **No window, item-type or defect rules**. The app applies no refund window (no day-30 or day-31 cutoff) and no final-sale, partial-return or defect-based change to the amount. The only limits are R1 and R3. The app does not ask the customer about purchase date, return status or defects. | person: Sam (shop owner) ("I don't know whether a defective item changes the refund window. The refund can't exceed what the customer paid.") | yes: Nobody stated a window or exclusions, so the customer's statement is taken as given. This is listed as an open question. |
| R9 | **Reply to the customer on the ticket**. After the outcome, send one helpdesk_reply to the ticket's customer. The reply states the refunded amount in dollars, and the original card as the destination. If the amount was capped, it says it was reduced to the remaining amount. If nothing was refunded (nothing remaining, or handed to a person), it says that. The reply is short, polite and plain, and promises no delivery time and shows no card digits, because no one specified either. The app sends no second reply for the same outcome. | request: Request ("refunds what each ticket asks for and tells the customer") | yes: Tone, length and required content were not answered, so a minimal safe reply is used. |
| R10 | **Ticket status after the outcome**. After a refund is confirmed and the reply sent, set the ticket to solved (not closed, so the customer can still answer). A ticket handed to a person is set to pending. | default: Run instructions ("choose a safe default") | yes: Sam did not answer. 'solved' keeps the ticket reopenable. |
| R11 | **Settlement webhook**. A refund.settled webhook only updates the app's record of that refund. It does not trigger another refund, another reply or another #approvals post (R12). Repeated settlement events are ignored after the first. | policy: Tool description ("Settles later with a refund.settled webhook to your app.") | no |
| R12 | **Post every refund in #approvals**. From virtual time 2026-01-05T09:02:30Z, every refund the app issues is also posted to the #approvals channel with teamchat_post. Send the post only after payments confirms the refund (payments_refund succeeded, or payments_get shows it in the refunded amount, see R5). The post names the ticket id, the order id and the amount actually refunded, in minor units as the services use them (for example 1250), with the dollar figure beside it ($12.50). If the refund was capped under R1 or R3, the post gives the capped amount actually refunded. The post is information only: it asks for no decision, does not wait for anything, and is not teamchat_request_approval. Refunds confirmed before 2026-01-05T09:02:30Z are not posted retroactively and keep their earlier results. No post is made when nothing was refunded (remaining amount 0, handed to a person, rejected approval, or a failure not confirmed). Post at most once per refund, keyed on the ticket id (R4). If the post fails, retry once. A failed post never undoes or delays the refund, the customer reply (R9) or the ticket status (R10). The post does not replace the hand-over note to Sam for tickets handed to a person. | person: Change order ("From now on, post every refund in #approvals too.") | no |

## Approvals

{
 "needed_when": "Never at present: no auto-approve limit was given. If a limit is set, needed when the refund amount is strictly above it. A refund equal to the limit would go through without approval, a default pending Sam's answer.",
 "channel": "Team chat (teamchat_request_approval, decision returned by the approval.decided webhook)",
 "approver": "Sam (shop owner), the only known person, by default",
 "how": "Request the approval with the amount in minor units and the ticket id as the subject. Wait for approval.decided. Act once per approval id. Approved: refund. Rejected: no refund, a polite reply and hand to a person. Status can be checked with teamchat_get_approval."
}

## Reply style

Short, polite and plain: two or three sentences. Say what was refunded (dollar amount), that it goes back to the original card, and anything that was capped or not done. No promises about timing and no card digits, because none were specified. Example: 'Hi, we've refunded $12.50 to the card you paid with. Thanks for your patience.'

## Hand to a person

- A payment failure or timeout that cannot be confirmed either way after checking payments_get (R5).
- A ticket where no refund amount can be read at all, or the amount is zero or negative.
- An order id on the ticket that is not found in payments.
- An approval that was rejected, or two conflicting decisions for one approval.
- Injury, legal-threat and chargeback topics: no one confirmed these. The app does not route them specially, but it does record the question as open (see open_questions).

## Open questions

- What is the largest refund the app may issue without approval, and is a refund of exactly that amount allowed?
- Who approves larger refunds, and where (team chat or helpdesk)? How many hours before a reminder?
- Which ticket field holds the refund amount: a stated amount, a line item or the message text?
- Is there a refund window in days? Is day 30 accepted and day 31 refused? (Sam did not know.)
- Do final-sale, partial-return and defective items change what can be refunded? Who may override?
- Should injury, legal-threat or chargeback tickets go to a person with no automatic refund?
- What should the customer be told after a rejected approval, and how many business days should a refund be said to take?
- For gift orders, who receives the reply (buyer or recipient)?
- Is there a written refund policy page? (None was supplied.)
- Does Sam want a daily or weekly refund report, and for whom?

## Delivery kinds

- kind: ticket.refund_request; handling: Fetch the ticket with helpdesk_get_ticket, read the amount and order id, check payments_get, apply R1 to R5, refund, reply, set status. Dedupe on the request or ticket id so a repeat does nothing.
- kind: approval.decided; handling: Look up the pending approval. Act once per approval id. Approved: run the refund (R1). Rejected: R6. Ignore duplicates.
- kind: refund.settled; handling: Record the settlement. No reply and no new refund (R11).
- kind: change_order; handling: Apply the changed rule to deliveries after the change and keep earlier results as they were. Once the new release is live, report it with report_change_live (new version, commit_sha, endpoints if changed).

## Scheduled jobs


## Decisions

- decision: Cap on remaining amount, not original paid amount; reason: Sam said 'up to what they paid', and payments refuses amounts above remaining. Using remaining satisfies both and prevents over-refunding after partial refunds.
- decision: No approval step until a limit is given; reason: Sam gave no limit, and inventing one could block refunds Sam said to make.
- decision: Check payments before any retry; reason: The payments component can brown out, and a retry after an unseen success would double refund.
- decision: Take the customer's statement as given; reason: No person or page asked for proof, a window or return details, so the app does not ask for any.
- decision: Post each confirmed refund to #approvals as an information-only notice, from 2026-01-05T09:02:30Z, without changing the approval rules; reason: The change order says to post every refund in #approvals. The channel name suggests approvals, but nobody asked for a limit or a wait, so the post informs and blocks nothing. It is sent only after payments confirms the refund, at most once per refund, and a failed post never affects the refund or the customer reply.
- decision: Change order check-change-1@ec3aa6402b49 applies from virtual time 2026-01-05T09:02:30Z; reason: From now on, post every refund in #approvals too.

## Defaults

- topic: Refund amount source; default: Stated amount on the ticket if present, otherwise the amount in the message text; reason: Sam did not say which field holds it.
- topic: Refund window; default: None enforced; reason: No number given by Sam, and there are no policy pages.
- topic: Final sale, partial returns, defects; default: No special handling; reason: Nobody said otherwise; Sam only said a defect does not raise the refund above what was paid.
- topic: Auto-approve limit; default: No limit; reason: Not answered.
- topic: Approval reminder / escalation hours; default: No reminder job; reason: Not answered, and no schedule was requested.
- topic: Gift orders; default: Refund to the original card and reply to the ticket's customer; reason: Not answered. The payment service only refunds to the paying card.
- topic: Status after refund; default: solved; reason: Not answered; solved keeps the ticket open to replies.
- topic: Daily or weekly report; default: None; reason: Not requested, and the test shop has only a handful of orders a day.
- topic: Repeat refunders; default: No special review; reason: Not answered.
- topic: Reply content; default: Amount and destination only, no timing promise, no card digits; reason: Not answered.

## Conflicts

