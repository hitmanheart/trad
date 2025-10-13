from zcore.domain.market_env_judge import MarketEnvironment, MarketEnvJudge
from zcore.enums import TraderType

judge = MarketEnvJudge()
result = judge.get_trader_environment_score(TraderType.STABLE, MarketEnvironment.BULL_MARKET)
print(f"Result type: {type(result)}")
print(f"Result value: {result}")
