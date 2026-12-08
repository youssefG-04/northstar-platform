"""The API document names each schema once. Two schema classes with the same name would share one OpenAPI component,
and the generated client would silently describe only one of them (found in S1.10b)."""

from collections import defaultdict

from ninja import Schema

from northstar.api import api


def test_every_api_schema_has_its_own_name() -> None:
    api.get_openapi_schema()  # imports every router
    found: dict[str, set[str]] = defaultdict(set)

    def walk(cls: type) -> None:
        for sub in cls.__subclasses__():
            if sub.__module__.startswith(("contexts.", "northstar.")):
                found[sub.__name__].add(f"{sub.__module__}.{sub.__qualname__}")
            walk(sub)

    walk(Schema)
    assert {name: places for name, places in found.items() if len(places) > 1} == {}
