import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock

# Mock sqlalchemy
mock_sqlalchemy = MagicMock()
mock_select = MagicMock()
mock_sqlalchemy.select = mock_select
sys.modules["sqlalchemy"] = mock_sqlalchemy

mock_sqlalchemy_ext_asyncio = MagicMock()
mock_AsyncSession = MagicMock()
mock_sqlalchemy_ext_asyncio.AsyncSession = mock_AsyncSession
sys.modules["sqlalchemy.ext.asyncio"] = mock_sqlalchemy_ext_asyncio

# Mock pydantic
mock_pydantic = MagicMock()
sys.modules["pydantic"] = mock_pydantic

# Mock packages.schemas.core
mock_schemas_core = MagicMock()
sys.modules["packages.schemas.core"] = mock_schemas_core

# Mock services.ingest.artifacts
mock_ingest_artifacts = MagicMock()
sys.modules["services.ingest.artifacts"] = mock_ingest_artifacts

# Mock db.models
mock_models = MagicMock()
mock_PublicAuditRecord = MagicMock()
mock_models.PublicAuditRecord = mock_PublicAuditRecord
sys.modules["packages.db.models"] = mock_models

# Now import the module to test
from services.ingest.public_audit_store import get_public_audit_record  # noqa: E402


def test_get_public_audit_record_found():
    db = AsyncMock()

    mock_record = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_record

    db.execute.return_value = mock_result

    mock_query = MagicMock()
    mock_select.return_value = mock_query
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query

    result = asyncio.run(get_public_audit_record(db, domain_key="test_key"))

    assert result is mock_record
    mock_select.assert_called_once_with(mock_PublicAuditRecord)
    db.execute.assert_called_once_with(mock_query)
    mock_query.where.assert_called_once()
    mock_query.limit.assert_called_once_with(1)
    mock_result.scalar_one_or_none.assert_called_once()


def test_get_public_audit_record_not_found():
    db = AsyncMock()

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None

    db.execute.return_value = mock_result

    mock_query = MagicMock()
    mock_select.return_value = mock_query
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query

    mock_select.reset_mock()

    result = asyncio.run(get_public_audit_record(db, domain_key="not_found_key"))

    assert result is None
    mock_select.assert_called_once_with(mock_PublicAuditRecord)
    db.execute.assert_called_once_with(mock_query)
    mock_query.where.assert_called_once()
    mock_query.limit.assert_called_once_with(1)
    mock_result.scalar_one_or_none.assert_called_once()
