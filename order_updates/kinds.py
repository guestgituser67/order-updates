from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

Kind = Literal["confirmed", "shipped", "out_for_delivery", "delivered", "ready_for_pickup"]
ChannelMode = Literal["auto", "sms", "whatsapp", "rcs"]

KINDS: tuple[Kind, ...] = get_args(Kind)
CHANNEL_MODES: tuple[ChannelMode, ...] = get_args(ChannelMode)


@dataclass(frozen=True)
class KindInfo:
    kind: Kind
    label: str
    preview: str
    has_buttons: bool
    order: int


KIND_INFO: dict[str, KindInfo] = {
    "confirmed": KindInfo(
        "confirmed",
        "Order confirmed",
        "Hi {customer_name}, we received your order {order_number}. We will text you when it ships.",
        False,
        0,
    ),
    "shipped": KindInfo(
        "shipped",
        "Shipped",
        "Hi {customer_name}, your order {order_number} has shipped.",
        False,
        1,
    ),
    "out_for_delivery": KindInfo(
        "out_for_delivery",
        "Out for delivery",
        "Your order {order_number} is out for delivery and should arrive on {delivery_date}.",
        True,
        2,
    ),
    "ready_for_pickup": KindInfo(
        "ready_for_pickup",
        "Ready for pickup",
        "Hi {customer_name}, your order {order_number} is ready for pickup at {pickup_location}.",
        False,
        3,
    ),
    "delivered": KindInfo(
        "delivered",
        "Delivered",
        "Hi {customer_name}, your order {order_number} was delivered. Thank you for your order.",
        True,
        4,
    ),
}

TRANSITIONS: dict[str, frozenset[str]] = {
    "confirmed": frozenset({"shipped", "out_for_delivery", "delivered"}),
    "shipped": frozenset({"out_for_delivery", "ready_for_pickup", "delivered"}),
    "out_for_delivery": frozenset({"ready_for_pickup", "delivered"}),
    "ready_for_pickup": frozenset({"delivered"}),
    "delivered": frozenset(),
}

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def kind_order(kind: str) -> int:
    info = KIND_INFO.get(kind)
    return info.order if info else len(KIND_INFO)
