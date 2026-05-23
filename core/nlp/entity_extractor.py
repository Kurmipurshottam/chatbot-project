"""
Entity Extraction Module
=========================
ML-based entity extraction using spaCy's NER model for general entities
(date, time, person, organization, location, money) combined with regex
patterns for domain-specific entities the ML model does not cover
(email, phone number, order ID, URL).
"""

import re
import logging

logger = logging.getLogger(__name__)

try:
    import spacy
    _nlp = spacy.load("en_core_web_sm")
    _SPACY_OK = True
except OSError:
    logger.warning(
        "spaCy model 'en_core_web_sm' not found. "
        "Run: python -m spacy download en_core_web_sm"
    )
    _nlp = None
    _SPACY_OK = False
except ImportError:
    logger.warning("spaCy not installed. Run: pip install spacy")
    _nlp = None
    _SPACY_OK = False

# spaCy NER label → our entity type name
_LABEL_MAP = {
    'DATE':     'date',
    'TIME':     'time',
    'PERSON':   'person',
    'ORG':      'organization',
    'GPE':      'location',
    'MONEY':    'money',
}

# Regex patterns for entities the ML model does not reliably handle
_REGEX_PATTERNS = {
    'email': re.compile(
        r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}',
        re.IGNORECASE,
    ),
    'phone': re.compile(
        r'(?:\+?\d{1,3}[\s\-]?)?'
        r'(?:\(?\d{2,4}\)?[\s\-]?)?'
        r'\d{3,4}[\s\-]?\d{4}',
    ),
    'order_id': re.compile(
        r'\b(?:ORD|ORDER|#)\s*[-]?\s*\d{4,10}\b',
        re.IGNORECASE,
    ),
    'url': re.compile(r'https?://[^\s<>"\']+'),
}


class EntityExtractor:
    """
    Extracts named entities from user messages using two layers:

    1. spaCy ML NER (en_core_web_sm) — handles date, time, person,
       organization, location, and money via a trained CNN model.
    2. Regex patterns — handles domain-specific entities (email, phone,
       order ID, URL) that the general ML model does not cover.

    Usage::

        extractor = EntityExtractor()
        entities  = extractor.extract("My order ORD-12345 arrives on Jan 5")
        # → {'order_id': ['ORD-12345'], 'date': ['Jan 5']}
    """

    def extract(self, text):
        """
        Args:
            text (str): raw user message.

        Returns:
            dict[str, list[str]]: entity_type → list of matched strings.
                                  Only types with at least one match are included.
        """
        results = {}

        # Layer 1: ML-based NER via spaCy
        if _SPACY_OK and _nlp:
            doc = _nlp(text)
            for ent in doc.ents:
                entity_type = _LABEL_MAP.get(ent.label_)
                if entity_type:
                    results.setdefault(entity_type, []).append(ent.text)
                    logger.debug("spaCy NER: %s → %s", entity_type, ent.text)

        # Layer 2: Regex for domain-specific entities
        for entity_type, pattern in _REGEX_PATTERNS.items():
            matches = [m.strip() for m in pattern.findall(text) if m.strip()]
            if matches:
                results[entity_type] = matches
                logger.debug("Regex NER: %s → %s", entity_type, matches)

        return results

    def add_pattern(self, name, pattern_str, flags=re.IGNORECASE):
        """Register a custom regex entity type at runtime."""
        _REGEX_PATTERNS[name] = re.compile(pattern_str, flags)
        logger.info("EntityExtractor: registered custom pattern '%s'.", name)

    def remove_pattern(self, name):
        """Remove a previously registered regex entity type."""
        _REGEX_PATTERNS.pop(name, None)

    @property
    def supported_entities(self):
        """All entity types this extractor can detect."""
        return list(_LABEL_MAP.values()) + list(_REGEX_PATTERNS.keys())
