import pytest
from app import handlers
from runtime.context import Context
from runtime.fakeworld import FakeWorld
from runtime.state import State
from runtime.llm import Llm

PRODUCT = "halden-trail"


def make_ctx(responses):
    fw = FakeWorld(responses)
    return Context(world=fw, state=State(":memory:"), llm=Llm()), fw


def line(paid):
    return {"line_id": "L1", "sku": "SKU-1", "name": "Trail item", "paid": paid,
            "list_price": paid, "final_sale": False, "kit_parts": [], "refunded": 0,
            "credited": 0, "remaining": paid}


def ticket(text="I would like to return this unused item."):
    return {"ticket_id": "T1", "ticket": {"customer": "C1", "email": "customer@example.com",
            "order_id": "O1", "channel": "email", "status": "open"}, "text": text,
            "replies": 0, "merged_into": None}


def order(delivered_on, paid):
    return {"order_id": "O1", "customer": "C1", "email": "customer@example.com",
            "delivered_on": delivered_on, "gift": False, "dispute_open": False,
            "lines": [line(paid)]}


def delivery(now):
    return {"product_id": PRODUCT, "request_id": "REQ-T1", "kind": "ticket.created",
            "virtual_now": now, "payload": {"ticket_id": "T1", "order_id": "O1"}}


def tool_name(call):
    return call.get("tool", call.get("name")) if isinstance(call, dict) else call[0]


def tool_args(call):
    return call.get("args", call) if isinstance(call, dict) else call[1]


def calls(fw, tool):
    return [c for c in fw.calls if tool_name(c) == tool]


def money_total(fw):
    return sum(tool_args(c)["amount"] for c in fw.calls
               if tool_name(c) in {"payments_refund", "payments_credit"})


def statuses(fw):
    return [tool_args(c)["status"] for c in calls(fw, "helpdesk_set_status")]


def replies(fw):
    return [tool_args(c)["text"] for c in calls(fw, "helpdesk_reply")]


def base_world(delivered_on, paid, **extra):
    responses = {
        "helpdesk_get_ticket": ticket(),
        "payments_get_order": order(delivered_on, paid),
        "payments_refund": {"refund_id": "RF1", "status": "accepted"},
        "payments_credit": {"credit_id": "CR1", "status": "accepted"},
        "payments_label": {"label_id": "LB1", "status": "created"},
        "helpdesk_reply": {"status": "sent"},
        "helpdesk_note": {"status": "created"},
        "helpdesk_set_status": {"status": "updated"},
        "helpdesk_customer_returns": {"customer": "C1", "days": 90, "return_count": 0,
                                       "returns": []},
    }
    responses.update(extra)
    return responses


@pytest.mark.money
async def test_r2_day_31_late_credit_includes_bonus():
    """R2, R5, R13: A late return receives the policy credit and its reply cites the governing clause."""
    ctx, fw = make_ctx(base_world("2026-11-01", 5000))
    await handlers.handle_delivery(ctx, delivery("2026-12-02T12:00:00Z"))
    assert money_total(fw) == 4620
    assert len(calls(fw, "payments_credit")) == 1
    assert not calls(fw, "payments_refund")
    assert statuses(fw)[-1] == "solved"
    assert any("R2" in r for r in replies(fw))


@pytest.mark.money
async def test_r2_day_60_late_credit_includes_bonus():
    """R2, R5, R13: A late return on the final eligible day receives the policy credit and a clause-based reply."""
    ctx, fw = make_ctx(base_world("2026-11-01", 5000))
    await handlers.handle_delivery(ctx, delivery("2026-12-31T12:00:00Z"))
    assert money_total(fw) == 4620
    assert len(calls(fw, "payments_credit")) == 1
    assert statuses(fw)[-1] == "solved"
    assert any("R2" in r for r in replies(fw))


@pytest.mark.money
async def test_r10_exact_new_approval_limit_needs_no_approval():
    """R1, R5, R10: A payout exactly at the approval limit proceeds without a team approval request."""
    ctx, fw = make_ctx(base_world("2026-11-01", 15800))
    await handlers.handle_delivery(ctx, delivery("2026-11-21T12:00:00Z"))
    assert money_total(fw) == 15000
    assert not calls(fw, "teamchat_request_approval")
    assert statuses(fw)[-1] == "solved"
    assert any("R1" in r for r in replies(fw))
