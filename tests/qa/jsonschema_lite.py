"""Draft 2020-12 subset for `shared/bridge.schema.json`. No extra pip dependency."""

from __future__ import annotations

from typing import Any


class SchemaError(AssertionError):
    """A JSON Schema violation with a JSON Pointer-ish path."""


def validate(instance: Any, schema: dict[str, Any], *, root: dict[str, Any] | None = None) -> None:
    document = root if root is not None else schema
    _check(instance, schema, document, path="$")


def _check(instance: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> None:
    if "$ref" in schema:
        _check(instance, _resolve(schema["$ref"], root), root, path)
        return
    if "oneOf" in schema:
        matched = 0
        errors: list[str] = []
        for index, option in enumerate(schema["oneOf"]):
            try:
                _check(instance, option, root, f"{path}/oneOf/{index}")
            except SchemaError as error:
                errors.append(str(error))
            else:
                matched += 1
        if matched != 1:
            raise SchemaError(f"{path}: oneOf matched {matched} options; {errors[:2]}")
        return
    if "const" in schema and instance != schema["const"]:
        raise SchemaError(f"{path}: expected const {schema['const']!r}, got {instance!r}")
    expected = schema.get("type")
    if expected is not None and not _type_ok(instance, expected):
        raise SchemaError(f"{path}: type {expected!r} rejected {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        raise SchemaError(f"{path}: {instance!r} not in enum")
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            raise SchemaError(f"{path}: minLength")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            raise SchemaError(f"{path}: maxLength")
    if isinstance(instance, bool):
        pass
    elif isinstance(instance, int | float) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            raise SchemaError(f"{path}: minimum")
        if "maximum" in schema and instance > schema["maximum"]:
            raise SchemaError(f"{path}: maximum")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            raise SchemaError(f"{path}: minItems")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            raise SchemaError(f"{path}: maxItems")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                _check(item, item_schema, root, f"{path}/{index}")
    if isinstance(instance, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in instance:
                raise SchemaError(f"{path}: missing required {name!r}")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for name, value in instance.items():
            if name in properties:
                _check(value, properties[name], root, f"{path}/{name}")
            elif additional is False:
                raise SchemaError(f"{path}: additional property {name!r}")


def _resolve(ref: str, root: dict[str, Any]) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise SchemaError(f"unsupported $ref {ref!r}")
    node: Any = root
    for part in ref[2:].split("/"):
        node = node[part]
    if not isinstance(node, dict):
        raise SchemaError(f"$ref {ref} is not an object")
    return node


def _type_ok(instance: Any, expected: str | list[str]) -> bool:
    names = (expected,) if isinstance(expected, str) else tuple(expected)
    return any(_matches(instance, name) for name in names)


def _matches(instance: Any, name: str) -> bool:
    if name == "object":
        return isinstance(instance, dict)
    if name == "array":
        return isinstance(instance, list)
    if name == "string":
        return isinstance(instance, str)
    if name == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if name == "number":
        return isinstance(instance, int | float) and not isinstance(instance, bool)
    if name == "boolean":
        return isinstance(instance, bool)
    if name == "null":
        return instance is None
    return False
