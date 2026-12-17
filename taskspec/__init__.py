"""Taskspec: one task schema for every team, over a shared ontology that learns."""
from .ontology import Ontology, load_ontology
from .spec import Issue, validate_spec, effective_spec
from .feed import instantiate, features, rank, learn, init_model, FEATURES

__all__ = [
    "Ontology", "load_ontology", "Issue", "validate_spec", "effective_spec",
    "instantiate", "features", "rank", "learn", "init_model", "FEATURES",
]
__version__ = "0.1.0"
