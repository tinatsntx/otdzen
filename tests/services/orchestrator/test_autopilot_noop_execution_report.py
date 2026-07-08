import pytest
from unittest.mock import AsyncMock, patch, MagicMock

import asyncio
import sys

# Isolate the sys.modules modifications to just this test module so we don't pollute other tests
# We can use a fixture to patch sys.modules temporarily during the test execution

@pytest.fixture(autouse=True)
def mock_heavy_dependencies():
    """Mock heavy or missing dependencies just for this module to allow it to run."""
    mocked_modules = {}
    modules_to_mock = [
        'fastapi',
        'fastapi.security',
        'jose',
        'passlib',
        'passlib.context',
        'openai',
        'anthropic',
        'twillio'
    ]

    for mod in modules_to_mock:
        if mod not in sys.modules:
            mock = MagicMock()
            sys.modules[mod] = mock
            mocked_modules[mod] = mock

    yield

    # We could theoretically clean up here, but in pytest since this is evaluated
    # at import time (when the module below is imported), we need the mocks to persist
    # However, to be cleaner, we should import the function dynamically inside the tests

# We do the dynamic import approach so sys.modules pollution doesn't happen at module load time
def get_func():
    with patch.dict('sys.modules'):
        # Mock what we need inside this isolated context
        for mod in ['fastapi', 'fastapi.security', 'jose', 'passlib', 'passlib.context', 'openai', 'anthropic', 'twillio']:
            if mod not in sys.modules:
                sys.modules[mod] = MagicMock()

        from services.orchestrator.autopilot_noop_execution import get_autopilot_noop_execution_report_by_key
        return get_autopilot_noop_execution_report_by_key

@pytest.mark.asyncio
async def test_get_autopilot_noop_execution_report_by_key_found():
    from packages.db.models import AutopilotNoopExecutionReport
    func = get_func()

    # Setup mock db session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_report = MagicMock(spec=AutopilotNoopExecutionReport)

    # Configure mock chain
    mock_db.execute.return_value = mock_result
    mock_result.scalar_one_or_none.return_value = mock_report

    # Call the function
    result = await func(mock_db, idempotency_key="test-key-123")

    # Assert result and calls
    assert result == mock_report
    mock_db.execute.assert_called_once()

@pytest.mark.asyncio
async def test_get_autopilot_noop_execution_report_by_key_not_found():
    func = get_func()

    # Setup mock db session
    mock_db = AsyncMock()
    mock_result = MagicMock()

    # Configure mock chain to return None
    mock_db.execute.return_value = mock_result
    mock_result.scalar_one_or_none.return_value = None

    # Call the function
    result = await func(mock_db, idempotency_key="non-existent-key")

    # Assert result and calls
    assert result is None
    mock_db.execute.assert_called_once()
