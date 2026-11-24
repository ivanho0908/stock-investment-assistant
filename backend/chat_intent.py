"""Shared chat request patterns."""
import re

ALLOCATION = re.compile(
    r'\b(?:allocat\w*|rebalanc\w*|redistribut\w*)\b|'
    r'\b(?:recommend|suggest|build|construct|create|change|adjust|revise)\b.{0,85}\bport?folio\b|'
    r'\b(?:how (?:can|should|would|do) i invest|where (?:can|should|would|do) i put)\b',
    re.I | re.S,
)
TILT = re.compile(r'\b(?:more|increase|overweight|larger|boost|raise|heavier)\b', re.I)
EXPLANATION = re.compile(r'^\s*(?:why\b|explain\b|what (?:is|are)\b|how much (?:is|did|was)\b)', re.I)
