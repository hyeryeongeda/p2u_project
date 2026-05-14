# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/pre_find_symbol_connectivities.py
# License: MIT (Microsoft Corporation)
"""Pre-classify graph symbol nodes into asset / valve / flow-direction sets."""

from pid_pipeline.core.regex_utils import (
    does_string_contain_at_least_one_number_and_one_letter,
    is_symbol_text_invalid,
)
from pid_pipeline.m7_topology.graph_service import (
    DEFAULT_ARROW_SYMBOL_LABEL,
    GraphService,
)
from pid_pipeline.m7_topology.pre_find_symbol_connectivities_response import (
    PreFindSymbolConnectivitiesResponse,
)
from pid_pipeline.m7_topology.symbol_node_keys import SymbolNodeKeysConfig

# Replaces config.flow_direction_asset_prefixes from Azure config
DEFAULT_FLOW_DIRECTION_ASSET_PREFIXES: frozenset[str] = frozenset({
    "Equipment/",
    "Piping/Endpoint/Pagination",
})

# Replaces config.valve_symbol_prefix from Azure config
DEFAULT_VALVE_SYMBOL_PREFIX: str = "Instrument/Valve/"

# Replaces config.symbol_label_prefixes_with_text from Azure config
DEFAULT_SYMBOL_LABEL_PREFIXES_WITH_TEXT: frozenset[str] = frozenset({
    "Equipment/",
    "Instrument/",
    "Piping/Endpoint/Pagination",
})


def pre_find_symbol_connectivities(
    graph_service: GraphService,
    arrow_symbol_label: str = DEFAULT_ARROW_SYMBOL_LABEL,
    flow_direction_asset_prefixes: frozenset[str] = DEFAULT_FLOW_DIRECTION_ASSET_PREFIXES,
    valve_symbol_prefix: str = DEFAULT_VALVE_SYMBOL_PREFIX,
    symbol_label_prefixes_with_text: frozenset[str] = DEFAULT_SYMBOL_LABEL_PREFIXES_WITH_TEXT,
    allow_untagged_symbols: bool = False,
) -> PreFindSymbolConnectivitiesResponse:
    """Pre-classify symbol nodes into asset / valve / flow-direction sets.

    :param allow_untagged_symbols: When True, symbols without a valid
        alphanumeric tag are still considered for asset classification as
        long as their LABEL matches a known prefix. This loosens the
        Azure default (which requires per-symbol tags like "P-101") so
        that datasets using class-level identification (e.g., SSAFY) still
        produce populated connectivity output. False (default) preserves
        the original Azure behavior.
    """
    symbol_label_prefixes_with_text_lowered_tuple = tuple(
        p.lower() for p in symbol_label_prefixes_with_text
    )
    flow_direction_asset_prefixes_lowered_tuple = tuple(
        p.lower() for p in flow_direction_asset_prefixes
    )

    symbol_nodes = graph_service.get_symbol_nodes()

    asset_symbol_ids: set[str] = set()
    asset_valve_symbol_ids: set[str] = set()
    flow_direction_asset_ids: set[str] = set()

    for symbol_node_id, symbol_node in symbol_nodes:
        symbol_label: str = symbol_node[SymbolNodeKeysConfig.LABEL_KEY]

        # 1. Arrows are never asset nodes.
        if symbol_label == arrow_symbol_label:
            continue

        text_missing = (
            SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY not in symbol_node
            or symbol_node[SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY] is None
            or symbol_node[SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY] == ""
        )
        if text_missing and not allow_untagged_symbols:
            # Azure default: symbols without a tag can't anchor asset graphs.
            continue

        # 2. Flow-direction asset anchors (label-prefix check; no text req).
        if symbol_label.lower().startswith(flow_direction_asset_prefixes_lowered_tuple):
            flow_direction_asset_ids.add(symbol_node_id)

        # 3. Asset symbol classification.
        label_prefix_ok = symbol_label.lower().startswith(
            symbol_label_prefixes_with_text_lowered_tuple)

        if text_missing and allow_untagged_symbols:
            # Class-level identification path: no tag needed.
            if label_prefix_ok:
                asset_symbol_ids.add(symbol_node_id)
                if symbol_label.lower().startswith(valve_symbol_prefix.lower()):
                    asset_valve_symbol_ids.add(symbol_node_id)
        else:
            # Azure path: require a valid alphanumeric tag string.
            symbol_text = symbol_node[SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY]
            if (does_string_contain_at_least_one_number_and_one_letter(symbol_text)
                and is_symbol_text_invalid(symbol_text) is False
                and label_prefix_ok):
                asset_symbol_ids.add(symbol_node_id)
                if symbol_label.lower().startswith(valve_symbol_prefix.lower()):
                    asset_valve_symbol_ids.add(symbol_node_id)

    return PreFindSymbolConnectivitiesResponse(
        asset_symbol_ids=asset_symbol_ids,
        asset_valve_symbol_ids=asset_valve_symbol_ids,
        flow_direction_asset_ids=flow_direction_asset_ids,
    )
