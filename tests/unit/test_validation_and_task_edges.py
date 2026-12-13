"""Edge cases found by the type checker: non-finite decimals and tasks loaded without a function."""

from __future__ import annotations

import pytest

from flaxon.tasks.task import Task, detached_task_function
from flaxon.validation.fields import DecimalField, FieldError


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_decimal_field_rejects_non_finite_values_with_a_field_error(value):
    # previously "NaN" raised TypeError/InvalidOperation from the comparison below, a 500 for the client
    with pytest.raises(FieldError):
        DecimalField(places=2).deserialize(value)


def test_decimal_field_still_accepts_normal_values():
    assert str(DecimalField(places=2).deserialize("12.34")) == "12.34"
    with pytest.raises(FieldError):
        DecimalField(places=2).deserialize("1.234")


@pytest.mark.asyncio
async def test_detached_task_fails_with_a_clear_message():
    task = Task(name="stored", func=detached_task_function)
    with pytest.raises(RuntimeError, match="loaded from storage"):
        await task.run()
