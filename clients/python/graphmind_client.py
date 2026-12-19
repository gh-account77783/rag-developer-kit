"""Compatibility with the 0.1 client for one release."""
import warnings

from rag_developer_kit_client import *  # noqa: F403
from rag_developer_kit_client import RagDev as GraphMind, RagDevError as GraphMindError, __version__

warnings.warn(
    "graphmind_client is deprecated. Use rag_developer_kit_client.RagDev before 0.3.",
    FutureWarning, stacklevel=2,
)
