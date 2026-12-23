import json
import re
from typing import Type, TypeVar, Any
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

class CoercionError(Exception):
    """Raised when output cannot be coerced into the target schema."""
    pass

def _coerce_value(val: Any, expected_type: Any) -> Any:
    """Recursively coerce raw values to match expected Pydantic field types."""
    if val is None:
        return val

    # Handle Origin types (like list[str], dict[str, Any], etc.)
    origin = getattr(expected_type, "__origin__", None)
    
    if origin is list or origin is list:
        if not isinstance(val, list):
            val = [val] if val is not None else []
        args = getattr(expected_type, "__args__", (Any,))
        item_type = args[0] if args else Any
        return [_coerce_value(item, item_type) for item in val]

    # Handle basic types
    if expected_type is int:
        if isinstance(val, (int, float)):
            return int(val)
        if isinstance(val, str):
            cleaned = re.sub(r"[^\d\-]", "", val)
            if cleaned:
                return int(cleaned)
        return 0

    if expected_type is float:
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            cleaned = re.sub(r"[^\d.\-]", "", val)
            if cleaned:
                return float(cleaned)
        return 0.0

    if expected_type is bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "on", "t")
        return bool(val)

    if expected_type is str:
        if not isinstance(val, str):
            return str(val)
        return val

    return val

def structural_repair(raw_data: dict, model: Type[BaseModel]) -> dict:
    """Inspects raw dictionary against Pydantic model fields and coerces types."""
    schema_fields = model.model_fields
    repaired = {}

    for field_name, field_info in schema_fields.items():
        expected_type = field_info.annotation
        
        if field_name not in raw_data:
            # Field missing from LLM response; check if it has a default
            if field_info.default is not PydanticUndefined and field_info.default is not None:
                repaired[field_name] = field_info.default
            continue

        raw_val = raw_data[field_name]
        repaired[field_name] = _coerce_value(raw_val, expected_type)

    return repaired

# Handle Pydantic v2 undefined import safely
try:
    from pydantic_core import PydanticUndefined
except ImportError:
    try:
        from pydantic.fields import Undefined as PydanticUndefined
    except ImportError:
        PydanticUndefined = ...

def coerce_and_validate(raw_output: str | dict, model: Type[T]) -> T:
    """
    Defensively parses raw LLM output (JSON string or dict), repairs structural type 
    mismatches, and validates against the target Pydantic model.
    """
    if isinstance(raw_output, str):
        # Clean markdown code blocks if present in LLM response
        cleaned_str = raw_output.strip()
        if cleaned_str.startswith("```"):
            cleaned_str = re.sub(r"^```(?:json)?\n?", "", cleaned_str)
            cleaned_str = re.sub(r"\n?```$", "", cleaned_str)
        
        try:
            data = json.loads(cleaned_str)
        except json.JSONDecodeError as e:
            raise CoercionError(f"Failed to parse LLM output as JSON: {e}. Raw output was: {raw_output}")
    elif isinstance(raw_output, dict):
        data = raw_output
    else:
        raise CoercionError(f"Unsupported input type for coercion: {type(raw_output)}")

    if not isinstance(data, dict):
        raise CoercionError(f"LLM output evaluated to {type(data)}, expected JSON object (dict).")

    # Attempt direct validation first
    try:
        return model.model_validate(data)
    except ValidationError:
        # Direct validation failed, attempt structural repair/coercion
        try:
            repaired_data = structural_repair(data, model)
            return model.model_validate(repaired_data)
        except Exception as err:
            raise CoercionError(f"Structural coercion failed for model {model.__name__}: {err}. Data: {data}")

=== tests/fixtures.py =
# Real-world malformed LLM outputs captured from agent execution logs

MALFORMED_FIXTURES = [
    {
        "name": "string_instead_of_int_and_float",
        "raw": '{"task_id": "TASK-9921", "priority": "5", "confidence": "0.875", "tags": ["backend", "urgent"], "is_complete": "false"}',
    },
    {
        "name": "scalar_instead_of_list",
        "raw": '{"task_id": "TASK-9922", "priority": 2, "confidence": 0.5, "tags": "security", "is_complete": true}',
    },
    {
        "name": "markdown_wrapped_json",
        "raw": 'Here is the result:\n```json\n{"task_id": "TASK-9923", "priority": "1", "confidence": "0.99", "tags": ["refactor"], "is_complete": "yes"}\n```',
    },
    {
        "name": "dict_input",
        "raw": {"task_id": 9924, "priority": "3", "confidence": 0.4, "tags": ["ui"], "is_complete": 1}
    }
]

=== tests/test_schemasafe.py =
import pytest
from pydantic import BaseModel
from schemasafe import coerce_and_validate, CoercionError
from tests.fixtures import MALFORMED_FIXTURES

class TaskResult(BaseModel):
    task_id: str
    priority: int
    confidence: float
    tags: list[str]
    is_complete: bool

def test_valid_input():
    valid_json = '{"task_id": "TASK-001", "priority": 3, "confidence": 0.95, "tags": ["test"], "is_complete": true}'
    result = coerce_and_validate(valid_json, TaskResult)
    assert result.task_id == "TASK-001"
    assert result.priority == 3
    assert result.confidence == 0.95
    assert result.tags == ["test"]
    assert result.is_complete is True

def test_malformed_fixtures():
    for fixture in MALFORMED_FIXTURES:
        raw = fixture["raw"]
        result = coerce_and_validate(raw, TaskResult)
        
        # Assertions to guarantee strict types emerged from malformed state
        assert isinstance(result.task_id, str)
        assert isinstance(result.priority, int)
        assert isinstance(result.confidence, float)
        assert isinstance(result.tags, list)
        assert all(isinstance(t, str) for t in result.tags)
        assert isinstance(result.is_complete, bool)

def test_invalid_json_raises_coercion_error():
    bad_json = '{"task_id": "TASK-002", unquoted_key: invalid}'
    with pytest.raises(CoercionError):
        coerce_and_validate(bad_json, TaskResult)
