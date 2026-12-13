from __future__ import annotations

from functools import wraps
from typing import Any

from flaxon._attrs import tag


def graphql_type(name: str, description: str | None = None) -> Any:
    """Provide type behavior for GraphQL integration."""

    def decorator(cls: type) -> type:
        tag(cls, _graphql_name=name)
        tag(cls, _graphql_description=description)
        return cls

    return decorator


def graphql_field(description: str | None = None) -> Any:
    """Provide field behavior for GraphQL integration."""

    def decorator(func: Any) -> Any:
        func._graphql_field = True
        func._graphql_description = description
        return func

    return decorator


def graphql_query(name: str | None = None, description: str | None = None) -> Any:
    """Provide query behavior for GraphQL integration."""

    def decorator(func: Any) -> Any:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await func(*args, **kwargs)

        tag(wrapper, _graphql_query=True)
        tag(wrapper, _graphql_name=name or func.__name__)
        tag(wrapper, _graphql_description=description)
        return wrapper

    return decorator


def graphql_mutation(name: str | None = None, description: str | None = None) -> Any:
    """Provide mutation behavior for GraphQL integration."""

    def decorator(func: Any) -> Any:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await func(*args, **kwargs)

        tag(wrapper, _graphql_mutation=True)
        tag(wrapper, _graphql_name=name or func.__name__)
        tag(wrapper, _graphql_description=description)
        return wrapper

    return decorator


def graphql_subscription(name: str | None = None, description: str | None = None) -> Any:
    """Provide subscription behavior for GraphQL integration."""

    def decorator(func: Any) -> Any:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await func(*args, **kwargs)

        tag(wrapper, _graphql_subscription=True)
        tag(wrapper, _graphql_name=name or func.__name__)
        tag(wrapper, _graphql_description=description)
        return wrapper

    return decorator
