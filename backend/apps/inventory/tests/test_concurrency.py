"""Concurrent postings never oversell and never lose an update.

These tests use real transactions and several database connections at once.
"""

import threading
from collections.abc import Callable
from decimal import Decimal as D
from typing import Any

import pytest
from django.db import connection

from apps.inventory import services
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.inventory.services import InsufficientStock, MovementLine, default_location, reconcile

pytestmark = pytest.mark.django_db(transaction=True)


def run_together(count: int, work: Callable[[int], Any]) -> list[Any]:
    """Start ``count`` threads at the same moment; return each result or exception."""
    barrier = threading.Barrier(count)
    results: list[Any] = [None] * count

    def target(i: int) -> None:
        try:
            barrier.wait()
            results[i] = work(i)
        except Exception as exc:  # noqa: BLE001 - collected for assertions
            results[i] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=target, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def test_concurrent_issues_never_oversell(owner, org, materials, warehouse_a, stock_in):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10", "15")
    location = default_location(warehouse_a)

    def issue(_: int) -> Any:
        return services.post_movements(
            [MovementLine(location, cement, D("-2"), MovementType.ADJUSTMENT_OUT)], user=owner
        )

    results = run_together(8, issue)
    succeeded = [r for r in results if isinstance(r, list)]
    refused = [r for r in results if isinstance(r, InsufficientStock)]
    assert len(succeeded) == 5 and len(refused) == 3, results
    assert StockBalance.objects.get(variant=cement, location=location).on_hand == 0
    assert StockMovement.objects.filter(variant=cement).count() == 6
    assert reconcile(org.id) == []


def test_concurrent_reservations_and_issues_respect_available(owner, org, materials,
                                                              warehouse_a, stock_in):  # fmt: skip
    sand = materials["sand"]
    stock_in(sand, warehouse_a, "6", "80")
    location = default_location(warehouse_a)

    def work(i: int) -> Any:
        if i % 2:
            return services.reserve(location=location, variant=sand, quantity=D("2"),
                                    reference=f"SO-{i}", user=owner)  # fmt: skip
        return services.post_movements(
            [MovementLine(location, sand, D("-2"), MovementType.ADJUSTMENT_OUT)], user=owner
        )

    results = run_together(6, work)
    ok = [r for r in results if not isinstance(r, Exception)]
    assert all(isinstance(r, InsufficientStock) for r in results if isinstance(r, Exception))
    assert len(ok) == 3, results
    row = StockBalance.objects.get(variant=sand, location=location)
    assert row.on_hand >= row.reserved >= 0
    assert reconcile(org.id) == []


def test_first_receipts_into_a_new_location_do_not_collide(owner, org, materials, warehouse_a):
    pipe = materials["pipe"]
    location = default_location(warehouse_a)

    def receive(_: int) -> Any:
        return services.post_movements(
            [MovementLine(location, pipe, D("6"), MovementType.OPENING, unit_cost=D("9"))],
            user=owner,
        )

    results = run_together(5, receive)
    assert all(isinstance(r, list) for r in results), results
    assert StockBalance.objects.get(variant=pipe, location=location).on_hand == D("30")
    assert reconcile(org.id) == []
