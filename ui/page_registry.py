"""Page instance registry and caching utilities."""

from functools import cache

from ui.base_page import BasePage


@cache
def get_page_instance(page_cls: type[BasePage]) -> BasePage:
    """Return a singleton-like instance for the given page class."""
    return page_cls()


def render_page(page_cls: type[BasePage]) -> None:
    """Ensure the page is initialized once and render it."""
    page = get_page_instance(page_cls)
    page.ensure_initialized()
    page.render()
