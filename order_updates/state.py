from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.orm import Session

from .auth import AdminAuth
from .config import Settings
from .db import Database
from .ratelimit import RateLimiter
from .sentclient import SentGateway
from .updates import OrderService


@dataclass
class AppState:
    settings: Settings
    db: Database
    gateway: SentGateway
    service: OrderService
    auth: AdminAuth
    order_limiter: RateLimiter


def get_state(request: Request) -> AppState:
    state: AppState = request.app.state.services
    return state


def get_session(request: Request) -> Iterator[Session]:
    with get_state(request).db.session() as session:
        yield session
