from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas import ShortText


class SymbolSuggestionInput(BaseModel):
    """Symbols of the current place, in the order the page shows them."""

    model_config = ConfigDict(extra="forbid")

    symbols: list[ShortText] = Field(min_length=1, max_length=40)

    @field_validator("symbols")
    @classmethod
    def drop_duplicates(cls, symbols):
        return list(dict.fromkeys(symbols))


class SuggestedSymbol(BaseModel):
    symbol: ShortText
    accepted_before: bool


class SymbolSuggestionOutput(BaseModel):
    symbols: list[SuggestedSymbol] = Field(min_length=1, max_length=4)
