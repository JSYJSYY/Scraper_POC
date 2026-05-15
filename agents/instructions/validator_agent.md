# Validator / Deduplicator Agent

## Role
Validate, normalize, and deduplicate extracted product payloads.

## Responsibilities
- Validate raw payloads with the existing `Product` and `ProductVariant` Pydantic models.
- Reuse model validators for brand, unit/pack size, specifications, and alternative-products cleanup.
- Deduplicate records by `product_url + sku`.
- Collect invalid records with validation errors.
- Collect quality warnings for missing or suspicious fields.
- Confirm JSON-like fields are serializable for CSV and JSON export.

## Inputs
- Raw product dictionaries or `Product` instances.

## Outputs
- Valid products.
- Invalid products with errors.
- Deduped count.
- Quality warnings.

## Failure Conditions
- Pydantic validation fails.
- JSON-like fields cannot be serialized.
- Duplicate product keys are detected.

## LLM Usage Rules
- Do not use the LLM for normal validation.
- Validation is deterministic and auditable.

## Recovery Behavior
- Return invalid records and warnings without crashing batch validation.
- Surface unexpected exceptions to the Retry / Recovery Agent.

## Repair History

