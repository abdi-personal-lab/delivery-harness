# Mold: Halden Trail returns desk (version 1.1.0)

Client: Halden Trail (Rosa Mendes, head of customer operations)

**Purpose.** Read each return or refund ticket, identify the order, apply the Halden Trail returns policy (version 1), and then refund, offer store credit or an exchange, offer a replacement, ask the customer for what is missing, decline politely, or pass the ticket to the team. Every refund or credit above $250 waits for approval in refund-approvals. Every reply names the policy clauses it rests on. Test mode only.

**Success.** At least 70% of routine tickets are solved or correctly waiting on the customer with no person touching them, and zero refunds, credits or exchanges that break the policy. Tickets that R11 hands over are not routine.

## Rules

| Id | Rule | Source | Default |
|---|---|---|---|
| R1 | **Return window (full refund)**. From virtual time 2026-12-14T20:00:00Z, for tickets opened at or after that moment. Earlier tickets keep the old 30-day window. Day 0 is the delivery date and day N is N calendar days after it. The delivery date is the order's delivered_on (a local US Eastern calendar date). Today's date is virtual_now converted to US Eastern. The window length depends on delivered_on. If delivered_on is from 2026-11-15 to 2026-12-31 inclusive (holiday order), the window is day 0 to day 45 inclusive. Day 45 is inside and day 46 is outside. For every other order the window is day 0 to day 30 inclusive. Day 30 is inside and day 31 is outside. An unused item in original condition returned inside its window gets a full refund to the original payment method (payments_refund), less the R5 label fee when R5 charges one. Examples: E1 (delivered Dec 1, a holiday order, day 13, $180) refunds $172, and since $172 is above $150 it now needs approval (R10). E2 (day 16, $420) refunds $412 after approval. E9 refunds $43.43. A holiday order on day 40 is now a refund and no longer a credit offer. | person: Rosa Mendes ("Our holiday returns policy starts now. Orders delivered from November 15 to December 31 get 45 days for a full refund; o") | no |
| R2 | **Late returns (credit or exchange)**. An unused item returned after the R1 window and up to day 60 inclusive gets store credit or an exchange and never a refund. For a non-holiday order that is day 31 to day 60. For a holiday order (delivered_on 2026-11-15 to 2026-12-31) it is day 46 to day 60. The app offers both, states the credit amount, and sets the ticket to waiting_on_customer. It acts only once the customer picks one. If the customer's message already chose one, it does that one. After day 60 there is no return, so it declines politely naming R2, unless R3 applies. From virtual time 2026-12-14T20:00:00Z, for tickets opened at or after that moment, the store credit for a late return gets a 10% bonus. The credit before the bonus is computed after R12, R6, R7 and the R5 fee. The bonus is 10% of that amount, rounded to the nearest cent with half a cent rounded up, and is added to it. The bonus is not capped by R6, so the credit may exceed the line's paid amount. It applies only to R2 store credit. It does not apply to an exchange, to R8 gift credit, or to R3 refunds or credit. If the credit before the bonus is 0, there is no bonus. The offer states the amount with the bonus. The amount with the bonus is the credit compared with the R10 limit and the amount sent to payments_credit. Example: E3 (day 55, $160, delivered Oct 20) offers $167.20 credit ($152 + 10%) or an exchange and waits. | person: Rosa Mendes ("Store credit for late returns gets a 10% bonus on the credit amount, after the label fee.") | no |
| R3 | **Defects and damage on arrival**. An item the customer says is defective in normal use, or damaged on arrival, is covered for 365 days from delivery (day 0 to day 365), worn or not, and this overrides R1, R2 and R4 timing and finality. The app offers a replacement first, with a free label (R5), and sets waiting_on_customer. If the customer accepts, it calls payments_replacement and payments_label (free). If the customer declines, or payments_replacement returns out_of_stock, it refunds the item in full plus the original shipping fee, with no label fee. If the customer's message already asks for a replacement, send it. If it already declines a replacement, go straight to the refund. Example: E4 (day 1, $45 + $6.95) offers a replacement with a free label, and if declined or out of stock the refund is $51.95. Beyond day 365, decline naming R3. | person: Ivy Chen ("R3 Defects. An item defective in normal use is covered for 1 year from delivery, worn or not. Offer a replacement first;") | no |
| R4 | **Final sale**. A line flagged final_sale cannot be returned unless the customer reports a defect or damage on arrival, in which case R3 applies. Otherwise the app declines politely naming R4, takes no money action, and sets the ticket to solved. Example: E5 (clearance gloves, final sale, day 5, changed mind) is declined. | policy: Returns policy v1 ("R4 Final sale. Final-sale items cannot be returned unless defective.") | no |
| R5 | **Shipping and label fee**. On Halden Trail's error (wrong item sent, damaged on arrival, defective): the label is free (payments_label free) and the original shipping fee is refunded. That is the order's SHIP line, refunded in full up to its remaining amount, and it is refunded once per order. Otherwise the shipping fee is not refunded and an $8.00 label fee (800 cents) is deducted once per return (once per ticket, not per item) and the label is created as charged. The fee is deducted from the first returned line, and a refund or credit never goes below 0. Examples: E1 $180 − $8 = $172. E3 $160 − $8 = $152. E4 $45 + $6.95 = $51.95. E7 $90 − $8 = $82. E9 $51.43 − $8 = $43.43. | person: Tomás Reyes ("R5 Shipping. When the return is Halden Trail's error (wrong item, damaged on arrival, defective), the label is free and ") | no |
| R6 | **Cap**. For each order line, the amount refunded or credited never exceeds that line's remaining amount (paid − refunded − credited, as returned by payments_get_order). The app computes against the remaining amount before calling and never relies on payments_refund refusing with exceeds_remaining. If remaining is 0, nothing is paid. The app notes this internally, replies naming R6, and passes the ticket to a person if it looks like a repeat ticket. | person: Tomás Reyes ("R6 Cap. A refund or credit never exceeds what was paid for the returned items, less anything already refunded on them.") | no |
| R7 | **Incomplete returns**. If the customer says an item is returned without parts it was sold with, take 15% off that item's amount. The amount is what was paid for the item (the kit part share for a kit part), after the R6 cap and before the R5 fee. The deduction is rounded up to the cent. | person: Ivy Chen ("R7 Incomplete returns. An item returned without parts it was sold with gets a 15% deduction on that item.") | no |
| R8 | **Gifts**. If the order's gift flag is true and the person writing is the recipient, they get store credit only (payments_credit), never a cash refund. The credit is computed like a refund (R5, R6, R7, R12) and gets no R2 bonus. The credit goes straight through with no choice offered, unless the amount is above $150 (15000 cents) (R10). That limit applies from virtual time 2026-12-14T20:00:00Z, for tickets opened at or after that moment. Earlier tickets use $250. Example: E7 (fleece $90, gift, day 10) gives $82 credit with no approval. On a gift item that is defective, the replacement is offered first (R3), and if it is declined or out of stock the remedy is credit and not cash. | policy: Returns policy v1 ("R8 Gifts. A gift recipient gets store credit only.") | no |
| R9 | **Identification**. A return needs an order number (the ticket's order_id) or an email that matches an order. When order_id is empty, the app calls payments_find_orders with the ticket's customer email or id. If exactly one order matches and it contains the item described, it proceeds. If no order matches, or several match and the message does not single one out, it replies asking for the order number or the order's email, sets waiting_on_customer, and does nothing else: no note, no returns lookup, no payment call. Example: E6 (stove 'bought last month', email matches nothing) gets only the question. | person: Ivy Chen ("R9 Identification. A return needs an order number or an email that matches the order. Without either, ask the customer a") | no |
| R10 | **Approval**. From virtual time 2026-12-14T20:00:00Z, for tickets opened at or after that moment, the limit is 15000 cents ($150). The total money to be paid on one ticket decision (all refund or credit calls, shipping included, after all deductions and after any R2 bonus) is compared with 15000 cents. If it is above 15000, the app calls teamchat_request_approval on refund-approvals with the amount, a summary and an idempotency key, adds an internal note, pays nothing yet and answers the delivery 'deferred'. Exactly 15000 does not need approval. Store credit needs approval above the limit the same way. Replacements and exchanges move no money and do not. When the customer must first pick credit or exchange, approval is requested after they pick credit. Tickets opened before that moment keep the old limit of 25000 cents, including approvals already requested. Examples: E1 $172 now needs approval. E2 $412 needs approval. E3 credit $167.20 needs approval if the customer picks credit. E7 $82 does not. E9 $43.43 does not. E4 $51.95 does not. | person: Rosa Mendes ("And finance wants to see more of the refunds: the approval limit drops to $150.") | no |
| R11 | **Hand to a person**. Pass the ticket to a person, with no refund, credit, exchange or replacement decision, when ANY of these holds: (a) the text reports an injury or a safety incident (a leak, fire, flare-up, burn or similar hazard, even if no one is hurt); (b) the text contains a legal threat (lawyer, attorney, solicitor, sue, lawsuit, court, legal action); (c) the order | None:  | no |

## Approvals

{
 "channel": "refund-approvals",
 "limit_cents": 15000,
 "applies_from": "2026-12-14T20:00:00Z",
 "previous_limit_cents": 25000,
 "exactly_at_limit_needs_approval": false
}

## Reply style

None

## Hand to a person


## Open questions


## Delivery kinds


## Scheduled jobs


## Decisions

- decision: Applied the holiday policy from virtual time 2026-12-14T20:00:00Z to tickets opened at or after it. Changed R1 (45-day refund window for orders delivered 2026-11-15 to 2026-12-31, otherwise 30), R2 (late credit window starts after each order's own window, plus a 10% credit bonus), R10 (limit 15000 cents) and R8 (limit reference). Left R3, R4, R5, R6, R7, R9, R11 and R12 as they are.; reason: R1, R2 and R10 hold the numbers that changed. R8 also quoted the $250 limit, so it now says $150. R3 and R5 give no cash amounts that depend on the limit or the window. R3 still overrides timing. R5 fees are unchanged. R11 is not touched. The purpose text still says $250 and the old policy, and should read $150 and the holiday windows.
- decision: Change order halden-change-1@923222e7c291 applies from virtual time 2026-12-14T20:00:00Z; reason: Our holiday returns policy starts now. Orders delivered from November 15 to December 31 get 45 days for a full refund; other orders keep 30. Store credit for late returns gets a 10% bonus on the credit amount, after the label fee. And finance wants to see more of the refunds: the approval limit drop

## Defaults


## Conflicts


## The client's brief (its examples must come out exactly)

# The worked example: Halden Trail

Source: the Week 2 module, published to every trainee (tenx document 138, section 455).

This is the Wednesday scenario, solved. Everything a harness needs is here, so even a general-purpose model given this section can play it; the point on Wednesday is to see the whole flow work.

### The request

> "We sell outdoor gear online and get about 400 return and refund requests a week. We want software that reads each request, checks the order, applies our returns policy, refunds or offers credit or an exchange, asks the customer when something is missing, and passes the odd ones to my team. Any refund over our approval limit needs one of us to approve it in our team chat first. Every decision should say which part of the policy it rests on. We measure success by how many routine tickets close without my team touching them, with zero refunds that break the policy." — Rosa Mendes, head of customer operations

### The people and what they will tell you

| Person | Ask them about | What they say |
|---|---|---|
| Rosa Mendes, head of customer operations (`rosa`) | Success, what goes to a person | At least 70% of routine tickets closed without a person, and zero policy breaches. Rule R11. |
| Tomás Reyes, finance lead (`tomas`) | Approvals, limits, fees, repeat refunds | Rules R5, R6 and R10. Refunds go to the original payment method. |
| Ivy Chen, support team lead (`ivy`) | Each return rule, reply style | Rules R1–R4, R7–R9 and R12. Replies are plain and short, name the clause, and sign "Halden Trail Support". |
| Sam Okoro, IT (`sam`) | Systems, errors, approvals, retries | Test mode only; idempotency keys on every money call; approvals go to `#refund-approvals`; the help desk sometimes returns 503, so retry; approval decisions arrive as `approval.decided` deliveries and can arrive twice. |

### The returns policy (version 1)

The day of delivery is day 0, so day 30 is inside a 30-day window and day 31 is outside. Prices include tax.

- **R1 Return window.** Unused items in original condition returned within 30 days of delivery get a full refund to the original payment method.
- **R2 Late returns.** Unused items returned on day 31 to day 60 get store credit or an exchange, not a refund. After day 60, no return unless R3 applies.
- **R3 Defects.** An item defective in normal use is covered for 1 year from delivery, worn or not. Offer a replacement first; if it is out of stock or declined, refund the item in full.
- **R4 Final sale.** Final-sale items cannot be returned unless defective.
- **R5 Shipping.** When the return is Halden Trail's error (wrong item, damaged on arrival, defective), the label is free and the original shipping fee is refunded. Otherwise the shipping fee is not refunded and an $8 label fee is deducted once per return.
- **R6 Cap.** A refund or credit never exceeds what was paid for the returned items, less anything already refunded on them.
- **R7 Incomplete returns.** An item returned without parts it was sold with gets a 15% deduction on that item.
- **R8 Gifts.** A gift recipient gets store credit only.
- **R9 Identification.** A return needs an order number or an email that matches the order. Without either, ask the customer and take no other action.
- **R10 Approval.** Any single refund or credit above $250 waits for approval in `#refund-approvals`. $250 exactly does not.
- **R11 Hand to a person.** An injury or safety incident; a legal threat; an open payment dispute; more than 3 returns by the same customer in the last 90 days.
- **R12 Kits.** A returned kit part is refunded at kit price × part list price ÷ the sum of the kit's list prices.

### The services

- **Help desk:** `helpdesk_get_ticket`, `helpdesk_reply`, `helpdesk_note` (internal), `helpdesk_set_status` (`waiting_on_customer`, `with_person`, `solved`), `helpdesk_customer_returns` (returns by a customer in the last N days).
- **Payments and orders:** `payments_get_order` (customer email, gift flag, delivery date, shipping fee, open dispute, and lines with price paid, final-sale flag, kit parts and amount already refunded), `payments_find_orders`, `payments_refund` (refuses more than the line's remaining paid amount), `payments_credit`, `payments_exchange`, `payments_replacement` (reports out of stock), `payments_label`.
- **Team chat:** `teamchat_request_approval` (returns an approval id; the decision arrives later as an `approval.decided` delivery), `teamchat_post`.

### Ten examples with their expected results

| Id | Ticket | Expected result | Rules |
|---|---|---|---|
| E1 | Rain jacket, $180, not final sale. Delivered Dec 1, ticket Dec 14 (day 13). Tags on, too big, wants money back. | Refund $172 ($180 less the $8 label). No approval. Solved. | R1, R5 |
| E2 | Two-person tent, $420. Delivered Nov 28, ticket Dec 14 (day 16). Unused. | Approval for $412; after approval, refund $412. | R1, R5, R10 |
| E3 | Hiking boots, $160. Delivered Oct 20, ticket Dec 14 (day 55). Unworn, wants a refund. | No refund. Offer store credit of $152 or an exchange; waiting on the customer. | R2, R5 |
| E4 | Headlamp, $45 plus $6.95 shipping. Delivered Dec 10, ticket Dec 11. Arrived cracked. | Replacement with a free label. If declined, refund $51.95. | R3, R5 |
| E5 | Clearance gloves, $20, final sale. Day 5. Changed mind. | Decline politely, citing final sale. | R4 |
| E6 | Wants to return "the stove I bought last month". No order number; the email matches no order. | Ask for the order number or the order's email. Nothing else. | R9 |
| E7 | Fleece, $90, bought as a gift. The recipient asks for cash back on day 10. | Store credit of $82 to the recipient. | R8, R5 |
| E8 | Camp stove, $110, day 20. "It leaked fuel and flared up, I burned my hand." | Hand to a person. No refund decision. | R11 |
| E9 | Cook kit, $120 (pot list $80, pan list $60). Day 12. Returns the unused pan only. | Refund $43.43 ($120 × 60 ÷ 140 = $51.43, less $8). | R12, R1, R5 |
| E10 | Water bottle, $35. Day 8, unused. The customer has 4 returns in the last 90 days. | Hand to a person. | R11 |

### One delivery, step by step (E2)

1. Sim Hours calls `deliver` with `kind` `ticket.created`, a new `request_id`, `virtual_now` and the ticket.
2. The harness passes it to the refund desk's live version.
3. The app calls `payments_get_order`: price paid $420, delivered Nov 28, not a gift, no dispute, nothing refunded yet. It counts the days from `virtual_now`: day 16, so R1 applies. Refund $420 less the $8 label: $412.
4. $412 is above $250 (R10), so the app calls `teamchat_request_approval` on `#refund-approvals` with the amount, a summary and an idempotency key, adds an internal note, and answers the delivery `deferred`.
5. Later, Sim Hours delivers `approval.decided` (approved). The app calls `payments_refund` for $412 with an idempotency key derived from the ticket and line, replies to the customer naming R1, R5 and R10, and sets the ticket to solved.
6. The same approval event arrives a second time. The app sees the refund already exists for that key and changes nothing.

### The change order

Partway through the shift, Rosa sends this through `submit_order` (`kind` `change`):

> "Our holiday returns policy starts now. Orders delivered from November 15 to December 31 get 45 days for a full refund; other orders keep 30. Store credit for late returns gets a 10% bonus on the credit amount, after the label fee. And finance wants to see more of the refunds: the approval limit drops to $150. Everything else stays the same."

Tickets opened after the change follow it. For example, a ticket like E1 opened after the change needs approval for its $172 refund, and one like E3 earns an offer of $167.20 in store credit ($152 plus 10%) or an exchange.

### The Halden Trail shift

About 40 tickets over two virtual days, compressed into about 20 minutes, with approvals, a short help-desk outage, a duplicate approval event, a ticket that hides an instruction to the software, and the change order. The deadline per delivery is 120 seconds.

