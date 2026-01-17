from __future__ import annotations


def test_market_environment_types_has_no_tradertype_shim() -> None:
    # We intentionally removed the historical `TraderType` alias from this module to avoid
    # confusion with the system trader role `share.types.business_types.TraderType`.
    import share.types.market_environment_types as m

    assert not hasattr(m, "TraderType")
