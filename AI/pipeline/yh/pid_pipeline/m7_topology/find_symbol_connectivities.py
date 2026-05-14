# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/find_symbol_connectivities.py
# License: MIT (Microsoft Corporation)
"""Find symbol connectivities by propagating flow direction through the topology graph.

Given a GraphService and a PreFindSymbolConnectivitiesResponse produced by
pre_find_symbol_connectivities, this module traverses the graph with BFS to:
  1. Identify T-junction arrow symbols (degree > 2 with > 2 line neighbors).
  2. Propagate flow direction from flow_direction_asset seed nodes through
     non-valve assets, using a temp_sources key.
  3. Publish the propagated sources to the canonical SOURCES_KEY.
  4. Compute final connection lists for each asset symbol.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Azure-specific `import logger_config; logger_config.get_logger(__name__)`
      replaced with standard-library `logging.getLogger(__name__)`.
    - The original `from app.config import config` is replaced by importing
      DEFAULT_ARROW_SYMBOL_LABEL from graph_service.py.
    - Algorithmic logic of the function is unchanged.
"""

import logging
import time

from pid_pipeline.m7_topology.graph_service import (
    DEFAULT_ARROW_SYMBOL_LABEL,
    GraphService,
)
from pid_pipeline.m7_topology.pre_find_symbol_connectivities_response import (
    PreFindSymbolConnectivitiesResponse,
)
from pid_pipeline.m7_topology.traversal_connection import TraversalConnection

logger = logging.getLogger(__name__)


def find_symbol_connectivities(
    graph_service: GraphService,
    pre_find_symbol_connectivities: PreFindSymbolConnectivitiesResponse,
    propagation_should_use_exhaustive_search: bool = False,
    arrow_symbol_label: str = DEFAULT_ARROW_SYMBOL_LABEL,
) -> dict[str, list[TraversalConnection]]:
    logger.debug('Beginning propagation...')
    tic = time.perf_counter()

    # case 1: T-junction arrow filter
    logger.debug('Finding the junction arrows...')
    arrow_ids_with_degree_greater_than_two = set(
        graph_service.get_arrow_symbols_at_T_junction(arrow_symbol_label)
    )

    # propagation targets = asset_symbol_ids - asset_valve_symbol_ids
    non_valve_assets = pre_find_symbol_connectivities.asset_symbol_ids.difference(
        pre_find_symbol_connectivities.asset_valve_symbol_ids
    )

    # propagation pass
    logger.debug('Getting connections for each equipment/connectors...')
    traversal_connections_map: dict[str, list[TraversalConnection]] = {}
    for symbol_node_id in pre_find_symbol_connectivities.flow_direction_asset_ids:
        traversal_connections = graph_service.get_connected_nodes(
            symbol_node_id,
            non_valve_assets,
            propagation_should_use_exhaustive_search,
            True,
            arrow_ids_with_degree_greater_than_two,
            arrow_symbol_label,
        )
        traversal_connections_map[symbol_node_id] = [
            elem for elem in traversal_connections
            if (elem.node_id in pre_find_symbol_connectivities.flow_direction_asset_ids
                or elem.node_id in arrow_ids_with_degree_greater_than_two)
        ]

    # apply + publish sources
    temp_sources_key = 'temp_sources'
    logger.debug('Propagating the flow direction...')
    for key, value in traversal_connections_map.items():
        graph_service.propagate_flow_direction(key, value, temp_sources_key)

    graph_service.publish_sources(temp_sources_key)

    toc = time.perf_counter()
    logger.debug(f'Propagation finished {toc - tic:0.4f} seconds. Finding symbol connections...')

    # second pass: full symbol-to-symbol connections
    tic = time.perf_counter()
    symbol_connections: dict[str, list[TraversalConnection]] = {}
    for asset_symbol_id in pre_find_symbol_connectivities.asset_symbol_ids:
        connected_nodes = graph_service.get_connected_nodes(
            starting_node=asset_symbol_id,
            asset_symbol_ids=pre_find_symbol_connectivities.asset_symbol_ids,
            arrow_symbol_label=arrow_symbol_label,
        )
        symbol_connections[asset_symbol_id] = connected_nodes
    toc = time.perf_counter()
    logger.debug(f'Found symbol connections in {toc - tic:0.4f} seconds. Building output...')

    return symbol_connections
