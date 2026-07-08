import pytest
from unittest.mock import MagicMock, AsyncMock
from services.automation.recovery import get_recovery_action_by_idempotency_key

@pytest.mark.asyncio
async def test_get_recovery_action_by_idempotency_key_found():
    """
    Test that when an action is found by idempotency key,
    it is correctly returned by the function.
    """
    db_mock = AsyncMock()
    result_mock = MagicMock()
    expected_action = MagicMock()

    # Setup mock behavior
    result_mock.scalar_one_or_none.return_value = expected_action
    db_mock.execute.return_value = result_mock

    # Execute function
    result = await get_recovery_action_by_idempotency_key(db_mock, "test-key-123")

    # Assertions
    assert result == expected_action
    db_mock.execute.assert_called_once()
    result_mock.scalar_one_or_none.assert_called_once()

@pytest.mark.asyncio
async def test_get_recovery_action_by_idempotency_key_not_found():
    """
    Test that when an action is not found by idempotency key,
    the function returns None.
    """
    db_mock = AsyncMock()
    result_mock = MagicMock()

    # Setup mock behavior
    result_mock.scalar_one_or_none.return_value = None
    db_mock.execute.return_value = result_mock

    # Execute function
    result = await get_recovery_action_by_idempotency_key(db_mock, "missing-key")

    # Assertions
    assert result is None
    db_mock.execute.assert_called_once()
    result_mock.scalar_one_or_none.assert_called_once()
