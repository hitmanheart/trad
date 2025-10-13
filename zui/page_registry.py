"""Page instance registry and caching utilities."""

from functools import cache

from zui.base.base_page import BasePage


@cache
def get_page_instance(page_cls: type[BasePage]) -> BasePage:
    """Return a singleton-like instance for the given page class."""
    return page_cls()


def clear_page_instance_cache() -> None:
    """Clear cached page instances to ensure code changes take effect.

    This is useful in development when hot-reloading does not recreate
    page objects and stale component methods remain in memory.
    """
    try:
        get_page_instance.cache_clear()
    except Exception:
        # Fallback: ignore cache clear errors
        pass


def render_page(page_cls: type[BasePage]) -> None:
    """Ensure the page is initialized once and render it."""
    page = get_page_instance(page_cls)
    page.ensure_initialized()
    page.render()
