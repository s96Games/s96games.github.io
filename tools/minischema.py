"""A JSON Schema subset validator (python3 stdlib only), enough for schema/game.schema.json.

Supported keywords: type, required, properties, additionalProperties (false), items, maxItems,
enum, const, pattern, minLength, maxLength, minimum, maximum. Like JSON Schema, a keyword
only applies to values of its own type. Any other keyword raises SchemaError, so a typo in
a schema fails loudly instead of being ignored. Metadata keywords ($schema, $id, title,
description) are allowed.

    errors = validate(instance, schema)   # list of "path: message" strings, [] when valid
"""
import re

META = {"$schema", "$id", "title", "description"}
KNOWN = {
    "type", "required", "properties", "additionalProperties", "items", "maxItems",
    "enum", "const", "pattern", "minLength", "maxLength", "minimum", "maximum",
} | META


class SchemaError(Exception):
    """The schema itself is wrong (unknown keyword, bad type name)."""


def _is_type(value, name):
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise SchemaError(f"unknown type name {name!r}")


def _same(a, b):
    """JSON equality: a boolean never equals a number; numbers compare by value."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _pattern_ok(pattern, text):
    # JSON Schema patterns are unanchored. Python's "$" also matches before a final newline,
    # so a string ending in "\n" is refused outright.
    return re.search(pattern, text) is not None and not text.endswith("\n")


def validate(instance, schema, path="$"):
    errors = []
    _check(instance, schema, path, errors)
    return errors


def _check(value, schema, path, errors):
    if not isinstance(schema, dict):
        raise SchemaError(f"{path}: schema must be an object")
    unknown = set(schema) - KNOWN
    if unknown:
        raise SchemaError(f"{path}: unsupported keyword(s) {sorted(unknown)}")

    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            errors.append(f"{path}: expected {' or '.join(names)}, got {_describe(value)}")
            return  # the other keywords assume the right type

    if "const" in schema and not _same(value, schema["const"]):
        errors.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and not any(_same(value, e) for e in schema["enum"]):
        errors.append(f"{path}: {value!r} is not one of {schema['enum']!r}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']} characters ({len(value)})")
        if "pattern" in schema and not _pattern_ok(schema["pattern"], value):
            errors.append(f"{path}: does not match {schema['pattern']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required property {key!r}")
        props = schema.get("properties", {})
        for key, sub in value.items():
            if key in props:
                _check(sub, props[key], f"{path}.{key}", errors)
            elif schema.get("additionalProperties", True) is False:
                errors.append(f"{path}: unexpected property {key!r}")

    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items ({len(value)})")
        if "items" in schema:
            for i, sub in enumerate(value):
                _check(sub, schema["items"], f"{path}[{i}]", errors)


def _describe(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"
