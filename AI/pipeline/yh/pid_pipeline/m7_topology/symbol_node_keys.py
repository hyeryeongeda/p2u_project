# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/config/symbol_node_keys_config.py
# License: MIT (Microsoft Corporation)
"""String constants for keys used in symbol node attribute dicts."""


class SymbolNodeKeysConfig:
    """Centralized string constants for the keys used in graph node
    attribute dicts.

    These keys are used as attribute names on networkx nodes representing
    symbols and lines in the topology graph. Centralizing them here keeps
    the rest of the m7_topology module from accidentally typing these
    strings inline.

    Note: TOP_X_KEY / TOP_Y_KEY / BOTTOM_X_KEY / BOTTOM_Y_KEY are
    deliberately camelCase to match the field names of
    pid_pipeline.core.bounding_box.BoundingBox so that node attribute
    dicts can be unpacked as BoundingBox(**node_attrs).
    """
    TYPE_KEY = 'type'
    LABEL_KEY = 'label'
    TEXT_ASSOCIATED_KEY = 'text_associated'
    TOP_X_KEY = 'topX'
    BOTTOM_X_KEY = 'bottomX'
    TOP_Y_KEY = 'topY'
    BOTTOM_Y_KEY = 'bottomY'
    SOURCES_KEY = 'sources'
