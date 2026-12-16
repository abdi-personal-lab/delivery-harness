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
