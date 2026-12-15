"""Requirements and uploaded documents (contract v1)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import Field

from .base import ZModel, opt

RequirementPriority = Literal["Low", "Medium", "High", "Critical"]
RequirementType = Literal["FUNCTIONAL", "NON_FUNCTIONAL"]


class Requirement(ZModel):
    id: Optional[str] = opt()
    requirementCode: str = Field(min_length=1)
    requirementType: RequirementType = "FUNCTIONAL"
    category: str = "General"
    summary: str = Field(min_length=3)
    description: str = ""
    actors: list[str] = Field(default_factory=list)
    businessRules: list[str] = Field(default_factory=list)
    workflows: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    acceptanceCriteria: list[str] = Field(default_factory=list)
    priority: RequirementPriority = "Medium"
    sourceSection: Optional[str] = opt()
    sourcePage: Optional[int] = opt(gt=0)
    sourceParagraph: Optional[str] = opt()
    isAmbiguous: bool = False
    ambiguityNotes: Optional[str] = opt()
    missingCriteria: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    unclearRules: list[str] = Field(default_factory=list)
    canBeAutomated: bool = True
    cannotAutomateReason: Optional[str] = opt()
    explicitFacts: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


DocumentProcessingStatus = Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]


class UploadedDocument(ZModel):
    id: str
    projectId: str
    title: str = Field(min_length=1)
    filename: Optional[str] = opt()
    mimeType: Optional[str] = opt()
    fileSizeBytes: Optional[int] = opt(ge=0)
    checksum: Optional[str] = opt()
    rawContent: Optional[str] = opt()
    version: str = "1.0"
    processingStatus: DocumentProcessingStatus = "PENDING"
    errorInformation: Optional[dict[str, Any]] = opt()
    metadata: Optional[dict[str, Any]] = opt()
    createdAt: str
    updatedAt: str
