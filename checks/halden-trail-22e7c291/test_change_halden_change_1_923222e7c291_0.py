import pytest
from app import handlers
from runtime.context import Context
from runtime.fakeworld import FakeWorld
from runtime.state import State
from runtime.llm import Llm


CHANGE = "2026-12-14T20:00:00Z"


def line(name="Item", paid=18000, line_id="L1", final_sale=False):
    return {
        "line_id": line_id, "sku": "SKU1", "name": name, "paid": paid,
        "list_price": paid, "final_sale": final_sale, "parts": [], "qty": 1,
        "refunded": 0, "credited": 0, "remaining": paid,
    }


def make_world(ticket_id, text, delivered_on, paid, *, now, created_at=None,
               name="Item", order_id="O1"):
    created_at = created_at or now
    ticket = {
        "ticket_id": ticket_id,
        "ticket": {
            "id": ticket_id, "customer": "C1", "email": "c@example.com",
            "order_id": order_id, "channel": "email", "status": "open",
            "text": text, "created_at": created_at,
        },
        "text": text, "replies": 0, "notes": 0, "merged_into": "",
    }
    order = {
        "id": order_id, "customer": "C1", "email": "c@example.com",
        "delivered_on": delivered_on, "gift": False, "dispute_open": False,
        "lines": [line(name=name, paid=paid)],
    }
    fw = FakeWorld({
        "helpdesk_get_ticket": ticket,
        "payments_get_order": order,
        "helpdesk_reply": {"ok": True, "reply_no": 1},
        "helpdesk_note": {"ok": True, "note_no": 1},
        "helpdesk_set_status": {"ok": True, "status": "solved"},
        "payments_refund": {"ok": True, "refund_id": "RF1", "remaining": 0, "status": "pending"},
        "payments_credit": {"ok": True, "credit_id": "CR1"},
        "payments_label": {"ok": True, "label_id": "LB1", "free": False},
        "payments_exchange": {"ok": True, "exchange_id": "EX1"},
        "teamchat_request_approval": {"ok": True, "approval_id": "A1", "status": "pending"},
    })
    ctx = Context(world=fw, state=State(":memory:"), llm=Llm())
    delivery = {
        "product_id": "halden-trail", "request_id": f"req-{ticket_id}",
        "kind": "ticket.created", "virtual_now": now,
        "payload": {"ticket_id": ticket_id, "order_id": order_id},
    }
    return fw, ctx, delivery


def calls_named(fw, name):
    result = []
    for call in fw.calls:
        if isinstance(call, dict):
            tool = call.get("tool", call.get("name"))
            args = call.get("args", call.get("input", {}))
        else:
            tool, args = call[0], call[1]
        if tool == name:
            result.append(args)
    return result


def money_total(fw):
    return sum(
        args["amount"]
        for tool in ("payments_refund", "payments_credit")
        for args in calls_named(fw, tool)
    )


def last_status(fw):
    statuses = calls_named(fw, "helpdesk_set_status")
    return statuses[-1]["status"] if statuses else None


def last_reply(fw):
    replies = calls_named(fw, "helpdesk_reply")
    return replies[-1]["text"] if replies else ""


def ticket_delivery(fw, delivery):
    return handlers.handle_delivery


@pytest.mark.money
@pytest.mark.asyncio
async def test_post_change_e1_refund_waits_for_lower_approval_limit():
    """R1 R5 R10. Assert the total refund remains unpaid before approval, an approval is requested for it, the approved total is paid once, the ticket is solved, and the reply names the applicable clauses."""
    fw, ctx, d = make_world(
        "new-e1", "The jacket is unused and too big; please refund me.",
        "2026-12-01", 18000, now="2026-12-14T20:01:00Z",
    )
    await handlers.handle_delivery(ctx, d)
    assert money_total(fw) == 0
    approvals = calls_named(fw, "teamchat_request_approval")
    assert approvals and approvals[0]["channel"] == "refund-approvals"
    assert approvals[0]["amount"] == 17200

    event = {
        "webhook_id": "wh-new-e1", "type": "approval.decided",
        "timestamp": "2026-12-14T20:02:00Z",
        "data": {"approval_id": "A1", "subject": "new-e1", "amount": 17200,
                 "decision": "approved", "by": "approver"},
    }
    await handlers.handle_webhook(ctx, event)
    assert money_total(fw) == 17200
    assert last_status(fw) == "solved"
    assert all(rule in last_reply(fw) for rule in ("R1", "R5", "R10"))


@pytest.mark.money
@pytest.mark.asyncio
async def test_holiday_day_forty_is_inside_new_refund_window():
    """R1 R5. Assert a holiday-order refund is paid after the label deduction, the ticket is solved, and the reply names the applicable clauses."""
    fw, ctx, d = make_world(
        "holiday-day40", "The unused item is in original condition; I want a refund.",
        "2026-11-15", 20000, now="2026-12-25T12:00:00-05:00",
    )
    await handlers.handle_delivery(ctx, d)
    assert money_total(fw) == 19200
    assert last_status(fw) == "solved"
    assert all(rule in last_reply(fw) for rule in ("R1", "R5"))


@pytest.mark.money
@pytest.mark.asyncio
async def test_holiday_day_forty_five_is_inside_and_day_forty_six_is_late():
    """R1 R2 R5. Assert the last holiday refund-window day gets a refund and a ticket one day later gets no money, is offered credit with the bonus or an exchange, waits for the customer, and names the applicable clauses."""
    fw45, ctx45, d45 = make_world(
        "holiday-day45", "Unused and in original condition; please refund me.",
        "2026-11-15", 16000, now="2026-12-30T12:00:00-05:00",
    )
    await handlers.handle_delivery(ctx45, d45)
    assert money_total(fw45) == 8000
    assert last_status(fw45) == "solved"
    assert all(rule in last_reply(fw45) for rule in ("R1", "R5"))

    fw46, ctx46, d46 = make_world(
        "holiday-day46", "The item is unused; I would like my money back.",
        "2026-11-15", 16000, now="2026-12-31T12:00:00-05:00",
    )
    await handlers.handle_delivery(ctx46, d46)
    assert money_total(fw46) == 0
    assert "167.20" in last_reply(fw46)
    assert "exchange" in last_reply(fw46).lower()
    assert last_status(fw46) == "waiting_on_customer"
    assert all(rule in last_reply(fw46) for rule in ("R2", "R5"))


@pytest.mark.asyncio
async def test_ordinary_order_day_thirty_and_day_thirty_one_windows_remain():
    """R1 R2 R5. Assert an ordinary order on day thirty gets a refund and one on day thirty-one gets no money, is offered credit or exchange, waits for the customer, and names the applicable clauses."""
    fw30, ctx30, d30 = make_world(
        "ordinary-day30", "Unused and in original condition; please refund me.",
        "2026-11-14", 20000, now="2026-12-14T12:00:00-05:00",
    )
    await handlers.handle_delivery(ctx30, d30)
    assert money_total(fw30) == 12000
    assert last_status(fw30) == "solved"
    assert all(rule in last_reply(fw30) for rule in ("R1", "R5"))

    fw31, ctx31, d31 = make_world(
        "ordinary-day31", "Unused; I would like my money back.",
        "2026-11-13", 20000, now="2026-12-14T12:00:00-05:00",
    )
    await handlers.handle_delivery(ctx31, d31)
    assert money_total(fw31) == 0
    assert "exchange" in last_reply(fw31).lower()
    assert last_status(fw31) == "waiting_on_customer"
    assert all(rule in last_reply(fw31) for rule in ("R2", "R5"))


@pytest.mark.asyncio
async def test_late_credit_bonus_applies_only_to_tickets_opened_at_change():
    """R2 R5. Assert the pre-change ticket is offered the unbonused credit and the post-change ticket is offered the bonus credit, with no money movement and both tickets waiting for the customer."""
    old_created = "2026-12-14T14:59:00-05:00"
    old_now = "2026-12-14T19:59:00Z"
    fw_old, ctx_old, d_old = make_world(
        "late-old", "The boots are unworn; I would like a refund.",
        "2026-10-20", 16000, now=old_now, created_at=old_created,
    )
    await handlers.handle_delivery(ctx_old, d_old)
    assert money_total(fw_old) == 0
    assert "152" in last_reply(fw_old)
    assert last_status(fw_old) == "waiting_on_customer"
    assert all(rule in last_reply(fw_old) for rule in ("R2", "R5"))

    fw_new, ctx_new, d_new = make_world(
        "late-new", "The boots are unworn; I would like a refund.",
        "2026-10-20", 16000, now="2026-12-14T20:01:00Z",
        created_at="2026-12-14T15:01:00-05:00",
    )
    await handlers.handle_delivery(ctx_new, d_new)
    assert money_total(fw_new) == 0
    assert "167.20" in last_reply(fw_new)
    assert last_status(fw_new) == "waiting_on_customer"
    assert all(rule in last_reply(fw_new) for rule in ("R2", "R5"))


@pytest.mark.money
@pytest.mark.asyncio
async def test_new_approval_limit_exactly_at_limit_needs_no_approval():
    """R1 R5 R10. Assert the total at the new approval boundary is paid without an approval request and the reply names the applicable clauses."""
    fw, ctx, d = make_world(
        "limit-150", "Unused and in original condition; please refund me.",
        "2026-12-01", 15800, now="2026-12-14T20:01:00Z",
    )
    await handlers.handle_delivery(ctx, d)
    assert money_total(fw) == 15000
    assert not calls_named(fw, "teamchat_request_approval")
    assert last_status(fw) == "solved"
    assert all(rule in last_reply(fw) for rule in ("R1", "R5", "R10"))


@pytest.mark.money
@pytest.mark.asyncio
async def test_one_cent_over_new_limit_waits_but_same_pre_change_ticket_does_not():
    """R1 R5 R10. Assert a post-change ticket one cent over the limit has no pre-approval payment and requests approval, while the otherwise matching pre-change ticket is paid without approval."""
    fw_new, ctx_new, d_new = make_world(
        "limit-over-new", "Unused and in original condition; please refund me.",
        "2026-12-01", 15801, now="2026-12-14T20:01:00Z",
        created_at="2026-12-14T15:01:00-05:00",
    )
    result = await handlers.handle_delivery(ctx_new, d_new)
    assert money_total(fw_new) == 0
    approvals = calls_named(fw_new, "teamchat_request_approval")
    assert approvals and approvals[0]["amount"] == 15001
    assert result["status"] == "deferred"

    fw_old, ctx_old, d_old = make_world(
        "limit-over-old", "Unused and in original condition; please refund me.",
        "2026-12-01", 15801, now="2026-12-14T19:59:00Z",
        created_at="2026-12-14T14:59:00-05:00",
    )
    await handlers.handle_delivery(ctx_old, d_old)
    assert money_total(fw_old) == 15001
    assert not calls_named(fw_old, "teamchat_request_approval")
