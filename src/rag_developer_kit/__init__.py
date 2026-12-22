"""RAG Developer Kit's general-purpose RAG application foundation."""

from .config import Settings
from .rag.components.contracts import Outcome, QueryResult

__all__ = ["Outcome", "QueryResult", "Settings"]
__version__ = "0.3.0"
