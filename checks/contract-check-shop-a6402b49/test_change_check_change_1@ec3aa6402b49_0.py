import pytest

from app import handlers
from runtime.context import Context
from runtime.fakeworld import FakeWorld
from runtime.llm import Llm
from runtime.state import State


CUTOFF = "2026-01-05T09:02:30Z"


def ticket(ticket_id="T-1", order_id="O-1", text="Please refund $12.50."):
    return {
        "ticket_id": ticket_id,
        "ticket": {
            "id": ticket_id,
            "customer": "customer-1",
            "order_id": order_id,
            "channel": "email",
            "created_at": "2026-01-15T10:00:00-05:00",
            "status": "open",
            "text": text,
        },
        "text": text,
        "replies": 0,
        "notes": 0,
        "merged_into": "",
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


def world(*, ticket_response=None, payment_response=None):
    return FakeWorld(
        {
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
            "teamchat_post": {
                "ok": True,
                "channel": "refund-approvals",
                "post_no": 1,
            },
            "teamchat_request_approval": {
                "ok": True,
                "approval_id": "A-1",
                "status": "pending",
            },
        }
    )


def context(fw):
    return Context(world=fw, state=State(":memory:"), llm=Llm())


def delivery(*, request_id="D-1", now=CUTOFF, ticket_id="T-1", order_id="O-1"):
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


def money_moved(fw):
    return sum(c.get("amount", 0) for c in calls(fw, "payments_refund")) + sum(
        c.get("amount", 0) for c in calls(fw, "payments_issue_credit")
    )


@pytest.mark.money
async def test_refund_post_starts_at_change_order_cutoff():
    """R1, R2, R9, R10, R12: Refunds issued from the change time onward are announced once with the confirmed amount."""
    fw = world(
        ticket_response=ticket(text="Please refund $50.00; the item arrived bent."),
        payment_response=payments(paid=5000, refunded=1250, remaining=3750),
    )
    await handlers.handle_delivery(context(fw), delivery(now=CUTOFF))

    assert money_moved(fw) == 3750
    assert len(calls(fw, "payments_refund")) == 1
    assert calls(fw, "payments_refund")[0]["amount"] == 3750
    assert calls(fw, "payments_issue_credit") == []
    assert calls(fw, "teamchat_request_approval") == []
    posts = calls(fw, "teamchat_post")
    assert len(posts) == 1
    assert posts[0]["channel"] == "approvals"
    post_text = posts[0]["text"]
    assert "T-1" in post_text and "O-1" in post_text
    assert "3750" in post_text and "$37.50" in post_text

    refund_index = next(i for i, c in enumerate(fw.calls) if (c.get("tool", c.get("name")) if isinstance(c, dict) else c[0]) == "payments_refund")
    post_index = next(i for i, c in enumerate(fw.calls) if (c.get("tool", c.get("name")) if isinstance(c, dict) else c[0]) == "teamchat_post")
    assert refund_index < post_index
    reply_text = calls(fw, "helpdesk_reply")[0]["text"].lower()
    assert "$37.50" in reply_text and "card" in reply_text
    assert "reduced" in reply_text or "remaining" in reply_text
    assert calls(fw, "helpdesk_set_status")[-1]["status"] == "solved"


@pytest.mark.money
async def test_refund_just_before_change_order_cutoff_is_not_posted():
    """R1, R2, R12: A refund confirmed before the change time keeps its earlier result without a channel notice."""
    fw = world()
    await handlers.handle_delivery(
        context(fw), delivery(now="2026-01-05T09:02:29Z")
    )

    assert money_moved(fw) == 1250
    assert len(calls(fw, "payments_refund")) == 1
    assert calls(fw, "teamchat_post") == []
    assert calls(fw, "teamchat_request_approval") == []
    assert len(calls(fw, "helpdesk_reply")) == 1
    assert calls(fw, "helpdesk_set_status")[-1]["status"] == "solved"


@pytest.mark.money
async def test_repeated_post_change_delivery_posts_only_once():
    """R4, R12: Repeating a delivery after the change causes no additional refund, notice, reply, or status update."""
    fw = world()
    ctx = context(fw)
    d = delivery(request_id="same-post-change-delivery", now="2026-01-05T09:02:31Z")
    await handlers.handle_delivery(ctx, d)
    before = (
        money_moved(fw),
        len(calls(fw, "teamchat_post")),
        len(calls(fw, "helpdesk_reply")),
        len(calls(fw, "helpdesk_set_status")),
    )
    await handlers.handle_delivery(ctx, d)
    after = (
        money_moved(fw),
        len(calls(fw, "teamchat_post")),
        len(calls(fw, "helpdesk_reply")),
        len(calls(fw, "helpdesk_set_status")),
    )

    assert before == after
    assert money_moved(fw) == 1250
    assert len(calls(fw, "teamchat_post")) == 1
    assert calls(fw, "teamchat_request_approval") == []


@pytest.mark.money
async def test_settlement_events_do_not_post_again_after_change():
    """R11, R12: Repeated settlement events update the refund record without another notice or customer action."""
    fw = world()
    ctx = context(fw)
    await handlers.handle_delivery(ctx, delivery(now="2026-01-05T09:02:31Z"))
    before = (
        money_moved(fw),
        len(calls(fw, "teamchat_post")),
        len(calls(fw, "helpdesk_reply")),
        len(calls(fw, "helpdesk_set_status")),
    )
    event = {
        "webhook_id": "WH-SETTLED-1",
        "type": "refund.settled",
        "timestamp": "2026-01-05T09:03:00Z",
        "data": {
            "refund_id": "RF-1",
            "order_id": "O-1",
            "amount": 1250,
            "status": "settled",
        },
    }
    await handlers.handle_webhook(ctx, event)
    event["webhook_id"] = "WH-SETTLED-2"
    await handlers.handle_webhook(ctx, event)
    after = (
        money_moved(fw),
        len(calls(fw, "teamchat_post")),
        len(calls(fw, "helpdesk_reply")),
        len(calls(fw, "helpdesk_set_status")),
    )

    assert before == after
    assert money_moved(fw) == 1250
    assert len(calls(fw, "teamchat_post")) == 1
