from typing import Literal
from pydantic import BaseModel, Field

SubQuestionPriority = Literal["high", "medium", "low"]


class SubQuestion(BaseModel):
    """Single bounded subquestion in a research plan (Section 5.1)."""

    id: str = Field(..., description="e.g. sq-1")
    question: str
    priority: SubQuestionPriority = Field(default="high")
    search_strategy: list[str] = Field(default_factory=list, description="Search query hints")


class ResearchPlan(BaseModel):
    """Structured research plan decomposed by Planner Agent (Section 5.1)."""

    research_question: str
    subquestions: list[SubQuestion] = Field(..., min_length=1, max_length=6)
    source_preferences: list[str] = Field(
        default_factory=lambda: ["primary sources", "official documentation", "peer-reviewed research"]
    )
    max_sources: int = Field(default=12, le=20)
