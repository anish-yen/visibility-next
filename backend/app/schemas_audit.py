from pydantic import BaseModel, Field, field_validator


class AuditCreateBody(BaseModel):
    primary_domain: str = Field(..., min_length=1, max_length=512)
    competitor_domains: list[str] = Field(default_factory=list)
    industry: str | None = Field(default=None, max_length=200)

    @field_validator("competitor_domains", mode="before")
    @classmethod
    def at_most_three_competitors(cls, v: object) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(x).strip() for x in v if str(x).strip()][:3]


class ManualAnswerIn(BaseModel):
    question: str = Field(..., min_length=3, max_length=300)
    answer: str = Field(..., min_length=1, max_length=20000)
    intent: str | None = Field(default=None, max_length=40)


class ManualAuditCreateBody(BaseModel):
    """Owner-only audit from answers copied out of ChatGPT by hand."""

    primary_domain: str = Field(..., min_length=1, max_length=512)
    competitor_domains: list[str] = Field(default_factory=list)
    category: str = Field(..., min_length=2, max_length=120)
    answer_source_label: str = Field(default="ChatGPT Pro", min_length=2, max_length=60)
    entries: list[ManualAnswerIn] = Field(..., min_length=1, max_length=30)

    @field_validator("competitor_domains", mode="before")
    @classmethod
    def at_most_three_competitors(cls, v: object) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(x).strip() for x in v if str(x).strip()][:3]


class CompetitorScoreOut(BaseModel):
    domain: str
    score: float
    label: str | None = None
    content_readiness: float | None = None


class PromptRowOut(BaseModel):
    id: str
    text: str
    mentioned: bool
    score: float
    intent: str | None = None
    names_brand: bool | None = None
    explanation: str | None = None
    competitor_mentions: list[str] = Field(default_factory=list)
    score_components: dict = Field(default_factory=dict)
    # The actual answer text this prompt was graded against. Served only on
    # the owner-scoped detail endpoint so the report can show its evidence.
    # None on the heuristic fallback path, which grades without an answer.
    answer: str | None = None


class ContentBriefOut(BaseModel):
    title: str
    body: str


class RecommendationOut(BaseModel):
    id: str
    title: str
    rationale: str
    priority_score: float
    recommendation_evidence: dict = Field(default_factory=dict)
    brief: ContentBriefOut | None = None


class AuditSummaryOut(BaseModel):
    id: str
    primary_domain: str
    status: str
    stage: str
    progress_percent: int
    visibility_score: float | None
    target_mention_rate: float | None = None
    created_at: str


class CheckoutResponseOut(BaseModel):
    """Either the audit started immediately (QA bypass) or the caller must
    redirect the browser to checkout_url to pay before it starts."""

    bypassed: bool
    audit: AuditSummaryOut | None = None
    checkout_url: str | None = None


class RewriteArtifactOut(BaseModel):
    artifact_type: str
    status: str
    bucket: str | None = None
    bucket_score: float | None = None
    format: str | None = None
    content: str | None = None
    changes_vs_pattern: list[str] = Field(default_factory=list)
    placeholders: list[str] = Field(default_factory=list)
    grounded_in: list[str | None] = Field(default_factory=list)
    error: str | None = None


class AuditDetailOut(AuditSummaryOut):
    industry: str | None
    competitor_domains: list[str]
    competitor_scores: list[CompetitorScoreOut]
    prompts: list[PromptRowOut]
    recommendations: list[RecommendationOut]
    rewrite_artifacts: list[RewriteArtifactOut] = Field(default_factory=list)
    crawl_summary: dict = Field(default_factory=dict)
    weak_prompt_buckets: dict = Field(default_factory=dict)
    score_components: dict = Field(default_factory=dict)
    error_message: str | None = None
    error_type: str | None = None


class BriefResponse(BaseModel):
    recommendation_id: str
    brief: ContentBriefOut


class CycleSummaryOut(BaseModel):
    snapshot_id: str | None = None
    cycle_number: int
    mention_rate: float | None = None
    lift: float | None = None
    decision: str | None = None
    decision_reason: str | None = None
    created_at: str | None = None
