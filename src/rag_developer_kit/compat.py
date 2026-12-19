"""Names accepted for the transition from 0.1 to 0.2."""
import warnings


def engine_name(value: str) -> str:
    if value == "graphmind":
        warnings.warn("Engine graphmind is deprecated. Use graph before 0.3.", FutureWarning, stacklevel=2)
        return "graph"
    return value


def environment(source: dict[str, str]) -> dict[str, str]:
    aliases = {"RAGDEV_" + name[len("GRAPHMIND_"):]: value
               for name, value in source.items() if name.startswith("GRAPHMIND_")}
    if aliases:
        warnings.warn("GRAPHMIND_ is deprecated. Use RAGDEV_ before 0.3.", FutureWarning, stacklevel=2)
    return aliases | source
