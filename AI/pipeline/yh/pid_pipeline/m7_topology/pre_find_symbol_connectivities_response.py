# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/pre_find_symbol_connectivities_response.py
# License: MIT (Microsoft Corporation)
from pydantic import BaseModel


class PreFindSymbolConnectivitiesResponse(BaseModel):
    """Classification of symbol ids produced by pre_find_symbol_connectivities.

    asset_symbol_ids:
        All "asset" symbols (equipment/instruments/pagination) with valid
        text associations.
    asset_valve_symbol_ids:
        Subset of asset_symbol_ids that are specifically valves.
    flow_direction_asset_ids:
        Symbols whose label starts with a flow-direction asset prefix
        (e.g. equipment, pagination). These seed the propagation step.
    """
    asset_symbol_ids: set[str]
    asset_valve_symbol_ids: set[str]
    flow_direction_asset_ids: set[str]
