"""BriefReady hybrid AI + deterministic requirement analysis engine."""

from .analyzer import BriefAnalyzer
from .gemini_service import GeminiService
from .knowledge import SAMPLE_PROJECTS

__all__ = ["BriefAnalyzer", "GeminiService", "SAMPLE_PROJECTS"]
