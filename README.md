# SchemaSafe: Defensive Pydantic Output Enforcement for LLM Agents

## The Real Problem
Chat models and reasoning agents frequently fail to honor strict Pydantic model field datatypes when returning structured outputs. Common failure modes include:
- Returning strings for numeric fields (e.g. `"42"` instead of `42` or `42.0`).
- Returning scalar values instead of arrays, or vice versa.
- Omitting required fields or returning `null` for non-nullable fields.
- Returning invalid ISO timestamps or malformed enum values.

These failures break downstream agent pipelines, throwing unhandled `ValidationError` exceptions and crashing autonomous loops.

## Why this Project Shape?
This is built as a **zero-dependency Python library & middleware layer** that wraps around any model provider response. It intercepts raw, malformed LLM outputs *before* Pydantic validation, applies deterministic structural coercion, runs field-level fallback imputation, and safely feeds the corrected payload into your Pydantic schemas. 

It includes a comprehensive test suite with fixture data simulating real-world LLM JSON failures, running completely offline with **zero API keys required**.

## Setup & Usage

### 1. Installation & Testing
Clone the repository and run the test suite using pytest:
```bash
python3 -m venv venv
source venv/bin/activate
pip install pydantic pytest
pytest -v
```

### 2. Basic Usage in Code
```python
from pydantic import BaseModel, Field
from schemasafe import coerce_and_validate

class UserProfile(BaseModel):
    id: int
    score: float
    tags: list[str]
    is_active: bool

# Malformed LLM output (common failure cases: strings for ints/floats, scalar for list)
raw_llm_json = '{"id": "109", "score": "98.5", "tags": "urgent", "is_active": "true"}'

# Safely coerce and validate
profile = coerce_and_validate(raw_llm_json, UserProfile)
print(profile)
# Output: id=109 score=98.5 tags=['urgent'] is_active=True
```

## Optional Real-LLM Integration
SchemaSafe is provider-agnostic. While it works primarily as a defensive parser on raw strings or dicts, you can plug in any LLM provider (OpenAI, Anthropic, Gemini) by passing their output string directly into `coerce_and_validate()`. No API keys are required for the library itself.
