"""Types for the AI assistant: what the model may return, and what the API sends back."""
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Intent = Literal["apply_leave", "request_swap", "publish_notice", "unsupported"]
MESSAGE_MAX = 500


class ParsedRequest(BaseModel):
    """The ONLY thing the model is allowed to produce. Dates stay as the words the user used."""

    model_config = ConfigDict(extra="forbid")

    intent: Intent
    # apply_leave
    leave_type: Literal["casual", "sick", "personal", "other"] | None = None
    start_date_text: str | None = None
    end_date_text: str | None = None
    reason: str | None = None
    # request_swap
    my_day: str | None = None
    my_period: int | None = Field(default=None, ge=1, le=20)
    colleague_name: str | None = None
    their_day: str | None = None
    their_period: int | None = Field(default=None, ge=1, le=20)
    swap_scope: Literal["day", "week", "permanent"] | None = None
    swap_date_text: str | None = None
    # publish_notice
    notice_title: str | None = None
    notice_body: str | None = None
    # set when the user asks to act for somebody else ("apply leave for Mr. Rao")
    on_behalf_of: str | None = None


ChoiceField = Literal["leave_type", "colleague_id", "my_entry_id", "target_entry_id", "swap_scope"]


class Choice(BaseModel):
    """A button the user can tap to answer a question without typing.
    Only these fields can be set this way, so a tampered client cannot write arbitrary data into a draft."""

    field: ChoiceField
    value: str = Field(max_length=100)
    label: str


class SummaryRow(BaseModel):
    label: str
    value: str


class ProposalOut(BaseModel):
    action_id: uuid.UUID
    action_type: str
    rows: list[SummaryRow]
    expires_at: datetime


class AssistantOut(BaseModel):
    kind: Literal["reply", "needs_input", "proposal"]
    text: str
    draft_id: uuid.UUID | None = None
    choices: list[Choice] | None = None
    proposal: ProposalOut | None = None


class AssistantStatusOut(BaseModel):
    enabled: bool


class AssistantMessageIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MESSAGE_MAX)] | None = None
    draft_id: uuid.UUID | None = None
    choice: Choice | None = None

    @model_validator(mode="after")
    def _exactly_one_of_text_or_choice(self):
        if (self.text is None) == (self.choice is None):
            raise ValueError("Send either text or a choice, not both and not neither.")
        return self
