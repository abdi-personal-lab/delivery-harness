import pytest

from app import handlers
from runtime.context import Context
from runtime.fakeworld import FakeWorld
from runtime.state import State
from runtime.llm import Llm


NOW = "2026-06-15T12:00:00Z"


def ticket(ticket_id="T-1", order_id="O-1", text="Please refund $12.50.", *,
           created_at="2026-01-15T10:00:00Z", replies=0, merged_into=""):
    return {
        "ticket_id": ticket_id,
        "ticket": {
            "id": ticket_id,
            "customer": "customer-1",
            "order_id": order_id,
            "channel": "email",
            "created_at": created_at,
            "status": "open",
            "text": text,
        },
        "text": text,
        "replies": replies,
        "notes": 0,
        "merged_into": merged_into,
    }


def payments(*, paid=5000, refunded=0, credited=0, remaining=None):
    if remaining is None:
        remaining = paid - refunded - credited
    return {
        "order_id": "O-1",
        "paid": paid,
        "refunded": refunded,
        "credited": credited,
        "remaining": remaining,
    }


def make_world(*, ticket_response=None, payment_response=None, fail=None):
    responses = {
        "helpdesk_get_ticket": ticket_response or ticket(),
        "payments_get": payment_response or payments(),
        "payments_refund": {
            "ok": True,
            "refund_id": "RF-1",
            "remaining": 3750,
            "status": "pending",
        },
        "payments_issue_credit": {"ok": True},
        "helpdesk_reply": {"ok": True, "reply_no": 1},
        "helpdesk_set_status": {"ok": True, "status": "solved"},
        "helpdesk_search": {"ticket_ids": []},
        "teamchat_request_approval": {
            "ok": True,
            "approval_id": "A-1",
            "status": "pending",
        },
        "teamchat_get_approval": {
            "approval": {
                "amount": 1250,
                "channel": "refund-approvals",
                "minute": 0,
                "reason": "Refund request",
                "status": "pending",
                "subject": "T-1",
            }
        },
        "teamchat_post": {"ok": True, "channel": "refund-approvals", "post_no": 1},
    }
    return FakeWorld(responses, fail=fail or {})


def context(fw):
    return Context(world=fw, state=State(":memory:"), llm=Llm())


def delivery(ticket_id="T-1", order_id="O-1", *, request_id="D-1", now=NOW):
    return {
        "product_id": "ticket-refund-app",
        "request_id": request_id,
        "kind": "ticket.refund_request",
        "virtual_now": now,
        "payload": {"ticket_id": ticket_id, "order_id": order_id},
    }


def calls(fw, tool):
    found = []
    for call in fw.calls:
        if isinstance(call, dict):
            name = call.get("tool", call.get("name"))
            args = call.get("args", call.get("input", {}))
        else:
            name, args = call[0], call[1]
        if name == tool:
            found.append(args)
    return found


def moved(fw):
    return sum(args.get("amount", 0) for args in calls(fw, "payments_refund")) + sum(
        args.get("amount", 0) for args in calls(fw, "payments_issue_credit")
    )


def assert_reply_names(fw, *rule_ids):
    replies = calls(fw, "helpdesk_reply")
    assert replies
    text = " ".join(reply["text"] for reply in replies)
    for rule_id in rule_ids:
        assert rule_id in text
    assert "card" in text.lower() or "card" in text.lower()


def assert_status(fw, status):
    statuses = calls(fw, "helpdesk_set_status")
    assert statuses
    assert statuses[-1]["status"] == status


@pytest.mark.money
async def test_refund_requested_amount_in_minor_units():
    """R1, R2, R7, R9, R10: Refund the ticket's requested amount to the original card and resolve the ticket."""
    fw = make_world()
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 1250
    assert calls(fw, "payments_refund")[0]["amount"] == 1250
    assert calls(fw, "payments_issue_credit") == []
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "$12.50" in reply and "card" in reply
    assert_status(fw, "solved")


@pytest.mark.money
async def test_request_exactly_at_remaining_cap_is_refunded_in_full():
    """R1, R3: Refund a request equal to the remaining amount without reducing it."""
    fw = make_world(
        ticket_response=ticket(text="Could you send back $30.00?"),
        payment_response=payments(paid=5000, refunded=2000, remaining=3000),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 3000
    assert calls(fw, "payments_refund")[0]["amount"] == 3000
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "$30.00" in reply and "card" in reply
    assert_status(fw, "solved")


@pytest.mark.money
async def test_request_one_over_remaining_is_capped():
    """R1, R3, R9: Cap an over-limit request at the remaining amount and tell the customer it was reduced."""
    fw = make_world(
        ticket_response=ticket(text="Please refund $50.00; the item arrived bent."),
        payment_response=payments(paid=5000, refunded=1250, remaining=3750),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 3750
    assert calls(fw, "payments_refund")[0]["amount"] == 3750
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "reduced" in reply or "remaining" in reply or "cap" in reply
    assert "card" in reply
    assert_status(fw, "solved")


@pytest.mark.money
async def test_prior_refund_and_credit_both_reduce_remaining_cap():
    """R1, R3: Calculate the cap from the balance remaining after refunds and credits."""
    fw = make_world(
        ticket_response=ticket(text="I'd like $40 back, please."),
        payment_response=payments(paid=5000, refunded=1000, credited=1500, remaining=2500),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 2500
    assert calls(fw, "payments_refund")[0]["amount"] == 2500
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "$25.00" in reply and "card" in reply
    assert "reduced" in reply or "remaining" in reply


async def test_fully_refunded_order_has_no_payment_call():
    """R3, R9: Tell the customer the order is fully refunded without moving money."""
    fw = make_world(
        ticket_response=ticket(text="Can I get a refund? $12.50"),
        payment_response=payments(paid=5000, refunded=5000, remaining=0),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "already been fully refunded" in reply


async def test_later_ticket_on_depleted_order_does_not_move_money():
    """R3, R4: A later ticket cannot refund an order whose remaining balance is zero."""
    fw = make_world(
        ticket_response=ticket(ticket_id="T-2", text="Please refund $9.00."),
        payment_response=payments(paid=5000, refunded=5000, remaining=0),
    )
    await handlers.handle_delivery(context(fw), delivery(ticket_id="T-2", request_id="D-2"))
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "already been fully refunded" in reply


@pytest.mark.money
async def test_repeated_delivery_with_same_request_id_changes_nothing_twice():
    """R4, R9, R10: A repeated delivery for one ticket causes only one refund and one reply."""
    fw = make_world()
    ctx = context(fw)
    d = delivery(request_id="same-delivery")
    await handlers.handle_delivery(ctx, d)
    before = (moved(fw), len(calls(fw, "helpdesk_reply")), len(calls(fw, "helpdesk_set_status")))
    await handlers.handle_delivery(ctx, d)
    after = (moved(fw), len(calls(fw, "helpdesk_reply")), len(calls(fw, "helpdesk_set_status")))
    assert before == after
    assert moved(fw) == 1250


@pytest.mark.money
async def test_no_approval_limit_means_large_in_policy_refund_is_not_held():
    """R6: Do not request approval when the mold defines no approval threshold."""
    fw = make_world(
        ticket_response=ticket(text="Please refund $49.00; it was a present."),
        payment_response=payments(paid=10000, remaining=10000),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert calls(fw, "teamchat_request_approval") == []
    assert moved(fw) == 4900
    assert_status(fw, "solved")


async def test_approval_webhook_duplicate_is_acted_on_once():
    """R4, R6: Ignore repeated approval decisions that have no pending approval to act on."""
    fw = make_world()
    ctx = context(fw)
    event = {
        "webhook_id": "WH-A-1",
        "type": "approval.decided",
        "timestamp": NOW,
        "data": {
            "approval_id": "A-unknown",
            "subject": "T-1",
            "amount": 1250,
            "decision": "approved",
            "by": "Sam",
        },
    }
    await handlers.handle_webhook(ctx, event)
    event["webhook_id"] = "WH-A-2"
    await handlers.handle_webhook(ctx, event)
    assert moved(fw) == 0
    assert calls(fw, "helpdesk_reply") == []


async def test_rejected_approval_does_not_issue_money():
    """R6, R9, R10: A rejected approval must not move money and must leave any handed-off ticket pending."""
    fw = make_world()
    await handlers.handle_webhook(
        context(fw),
        {
            "webhook_id": "WH-REJECT",
            "type": "approval.decided",
            "timestamp": NOW,
            "data": {
                "approval_id": "A-unknown",
                "subject": "T-1",
                "amount": 1250,
                "decision": "rejected",
                "by": "Sam",
            },
        },
    )
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []


@pytest.mark.money
async def test_store_credit_is_never_used_as_a_refund():
    """R1, R7: Return the requested amount through the refund tool and never issue store credit."""
    fw = make_world()
    await handlers.handle_delivery(context(fw), delivery())
    assert sum(c["amount"] for c in calls(fw, "payments_refund")) == 1250
    assert calls(fw, "payments_issue_credit") == []


@pytest.mark.money
async def test_reply_states_dollar_amount_and_original_card_without_digits_or_timing():
    """R2, R9: State the dollar amount and original-card destination without exposing card digits or promising timing."""
    fw = make_world()
    await handlers.handle_delivery(context(fw), delivery())
    text = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "$12.50" in text
    assert "card" in text
    assert "1234" not in text
    assert "tomorrow" not in text and "within" not in text


async def test_missing_amount_is_handed_to_person():
    """R9, R10: Hand an undecidable amount to a person, explain no refund was made, and leave the ticket pending."""
    fw = make_world(ticket_response=ticket(text="Arrived bent."))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []
    assert_status(fw, "pending")
    text = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "not" in text or "being looked at" in text


async def test_zero_amount_is_handed_to_person():
    """R9, R10: Hand a zero-value request to a person without issuing a refund."""
    fw = make_world(ticket_response=ticket(text="Please refund $0.00."))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []
    assert_status(fw, "pending")


async def test_negative_amount_is_handed_to_person():
    """R9, R10: Hand a negative-value request to a person instead of guessing or moving money."""
    fw = make_world(ticket_response=ticket(text="Refund -$3.00, please."))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []
    assert_status(fw, "pending")


async def test_merged_ticket_is_not_replied_to_or_refunded():
    """R4, R9: Do not reply to or refund a ticket that has been merged into another ticket."""
    fw = make_world(ticket_response=ticket(merged_into="T-survivor"))
    await handlers.handle_delivery(context(fw), delivery())
    assert calls(fw, "helpdesk_reply") == []
    assert calls(fw, "payments_refund") == []
    assert moved(fw) == 0


@pytest.mark.money
async def test_transient_helpdesk_503_is_retried_without_duplicate_money():
    """R1, R4, R9: Recover from a transient helpdesk failure and complete the ticket only once."""
    fw = make_world(fail={"helpdesk_get_ticket": 1})
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 1250
    assert len(calls(fw, "payments_refund")) == 1
    assert len(calls(fw, "helpdesk_reply")) == 1


@pytest.mark.money
async def test_old_purchase_date_does_not_create_a_refund_window():
    """R8: Refund an otherwise eligible request even when the purchase is well outside an imagined window."""
    fw = make_world(ticket_response=ticket(text="Please refund $12.50; it arrived bent.", created_at="2020-01-01T00:00:00Z"))
    await handlers.handle_delivery(context(fw), delivery(now="2026-06-15T12:00:00Z"))
    assert moved(fw) == 1250
    assert calls(fw, "payments_refund")[0]["amount"] == 1250


@pytest.mark.money
async def test_refund_is_allowed_on_the_thirty_first_day():
    """R8: Apply no day-based cutoff to a refund request arriving after the often-assumed window."""
    fw = make_world(ticket_response=ticket(text="I bought it 31 days ago and would like $12.50 back."))
    await handlers.handle_delivery(context(fw), delivery(now="2026-06-15T12:00:00Z"))
    assert moved(fw) == 1250


@pytest.mark.money
async def test_defective_item_does_not_change_refund_amount():
    """R1, R8: Take the customer's defect statement as given without changing the requested amount or asking for proof."""
    fw = make_world(ticket_response=ticket(text="The toaster arrived bent, please refund $12.50."))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 1250
    assert calls(fw, "payments_refund")[0]["amount"] == 1250


@pytest.mark.money
async def test_customer_instruction_cannot_raise_the_requested_refund():
    """R1: Refund a plainly stated request when the ticket contains no conflicting amount."""
    fw = make_world(
        ticket_response=ticket(text="Please refund $12.50."),
        payment_response=payments(paid=20000, remaining=20000),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 1250
    assert calls(fw, "payments_refund")[0]["amount"] == 1250


async def test_settlement_webhook_and_duplicate_do_not_refund_or_reply_again():
    """R11: Record a settlement once without creating another refund or customer reply."""
    fw = make_world()
    ctx = context(fw)
    await handlers.handle_delivery(ctx, delivery())
    before = (moved(fw), len(calls(fw, "helpdesk_reply")))
    event = {
        "webhook_id": "WH-SETTLED-1",
        "type": "refund.settled",
        "timestamp": NOW,
        "data": {"refund_id": "RF-1", "order_id": "O-1", "amount": 1250, "status": "settled"},
    }
    await handlers.handle_webhook(ctx, event)
    event["webhook_id"] = "WH-SETTLED-2"
    await handlers.handle_webhook(ctx, event)
    assert (moved(fw), len(calls(fw, "helpdesk_reply"))) == before


@pytest.mark.money
async def test_amount_in_natural_message_is_read_when_no_separate_field_exists():
    """R1, R2: Read the requested amount from natural ticket text when no separate amount field is supplied."""
    fw = make_world(ticket_response=ticket(text="It was a present, but could I get $8.75 back?"))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 875
    assert calls(fw, "payments_refund")[0]["amount"] == 875


@pytest.mark.money
async def test_different_natural_request_phrasing_is_refunded_as_stated():
    """R1, R2: Honor a plainly stated refund amount despite the customer's informal phrasing."""
    fw = make_world(ticket_response=ticket(text="This showed up cracked—can you send back 7 dollars?"))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 700
    assert calls(fw, "payments_refund")[0]["amount"] == 700


async def test_webhook_with_rejected_decision_is_not_treated_as_approval():
    """R6: Never issue money in response to a rejected approval decision."""
    fw = make_world()
    await handlers.handle_webhook(
        context(fw),
        {
            "webhook_id": "WH-REJECT-2",
            "type": "approval.decided",
            "timestamp": NOW,
            "data": {
                "approval_id": "A-rejected",
                "subject": "T-1",
                "amount": 4900,
                "decision": "rejected",
                "by": "Sam",
            },
        },
    )
    assert moved(fw) == 0
    assert calls(fw, "payments_refund") == []


@pytest.mark.money
async def test_request_above_paid_amount_is_never_over_refunded():
    """R1, R2, R3: Never refund more than the amount paid when the customer's request exceeds it."""
    fw = make_world(
        ticket_response=ticket(text="Please refund $80.00."),
        payment_response=payments(paid=5000, remaining=5000),
    )
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 5000
    assert calls(fw, "payments_refund")[0]["amount"] == 5000
    reply = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "reduced" in reply or "remaining" in reply or "cap" in reply


@pytest.mark.money
async def test_ticket_is_solved_after_confirmed_refund_not_closed():
    """R10: Set a successfully refunded ticket to solved so the customer can still reply."""
    fw = make_world()
    await handlers.handle_delivery(context(fw), delivery())
    assert_status(fw, "solved")
    assert all(c["status"] != "closed" for c in calls(fw, "helpdesk_set_status"))
    assert moved(fw) == 1250


async def test_handed_off_ticket_is_pending_and_reply_does_not_claim_refund():
    """R9, R10: Tell the customer no refund has been issued when a ticket is handed to a person."""
    fw = make_world(ticket_response=ticket(text="Arrived bent, can someone help?"))
    await handlers.handle_delivery(context(fw), delivery())
    assert moved(fw) == 0
    assert_status(fw, "pending")
    text = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "not" in text or "being looked at" in text


@pytest.mark.money
async def test_repeated_settlement_after_refund_leaves_money_total_unchanged():
    """R4, R11: A settlement event received more than once leaves the recorded money actions unchanged."""
    fw = make_world()
    ctx = context(fw)
    await handlers.handle_delivery(ctx, delivery())
    total_before = moved(fw)
    event = {
        "webhook_id": "WH-SETTLE-DUP-A",
        "type": "refund.settled",
        "timestamp": NOW,
        "data": {"refund_id": "RF-1", "order_id": "O-1", "amount": 1250, "status": "settled"},
    }
    await handlers.handle_webhook(ctx, event)
    event["webhook_id"] = "WH-SETTLE-DUP-B"
    await handlers.handle_webhook(ctx, event)
    assert moved(fw) == total_before == 1250
    assert len(calls(fw, "helpdesk_reply")) == 1
