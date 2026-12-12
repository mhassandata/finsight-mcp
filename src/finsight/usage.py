from dataclasses import dataclass
from decimal import Decimal


MILLION = Decimal("1000000")


@dataclass
class UsageTracker:

    input_price: Decimal
    cached_input_price: Decimal
    output_price: Decimal
    budget_usd: Decimal

    questions: int = 0
    requests: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    total_cost: Decimal = Decimal("0")

    def record(self, usage) -> Decimal:
        """Record token usage and estimate API cost."""

        input_tokens = usage.input_tokens
        output_tokens = usage.output_tokens

        details = getattr(
            usage, "input_tokens_details", None
        )

        cached_tokens = (
            getattr(details, "cached_tokens", 0) or 0
        )

        cached_tokens = min(
            input_tokens, max(0, cached_tokens)
        )

        uncached_tokens = input_tokens - cached_tokens

        cost = (
            Decimal(uncached_tokens) * self.input_price
            + Decimal(cached_tokens) * self.cached_input_price
            + Decimal(output_tokens) * self.output_price
        ) / MILLION

        self.questions += 1
        self.requests += usage.requests
        self.input_tokens += input_tokens
        self.cached_tokens += cached_tokens
        self.output_tokens += output_tokens
        self.total_tokens += usage.total_tokens
        self.total_cost += cost

        return cost

    @property
    def remaining_budget(self) -> Decimal:
        return max(
            Decimal("0"),
            self.budget_usd - self.total_cost,
        )

    @property
    def budget_exceeded(self) -> bool:
        return self.total_cost >= self.budget_usd

    def summary(self) -> None:
        """Display cumulative session usage."""

        print("\n" + "=" * 55)
        print("FINSIGHT AI - SESSION USAGE")
        print("=" * 55)

        print(f"Questions       : {self.questions:,}")
        print(f"API requests    : {self.requests:,}")
        print(f"Input tokens    : {self.input_tokens:,}")
        print(f"Cached tokens   : {self.cached_tokens:,}")
        print(f"Output tokens   : {self.output_tokens:,}")
        print(f"Total tokens    : {self.total_tokens:,}")
        print(f"Estimated cost  : ${self.total_cost:.6f}")
        print(f"Session budget  : ${self.budget_usd:.2f}")
        print(f"Remaining budget: ${self.remaining_budget:.6f}")

        print("=" * 55)