"""Deprecated 0.1 import path. Use rag_developer_kit."""
import sys
import warnings

from rag_developer_kit import Outcome, QueryResult, Settings, __version__, config

warnings.warn("graphmind is deprecated. Import rag_developer_kit before 0.3.", FutureWarning, stacklevel=2)
sys.modules[__name__ + ".config"] = config
