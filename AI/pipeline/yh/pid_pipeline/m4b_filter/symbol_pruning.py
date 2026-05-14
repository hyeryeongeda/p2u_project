# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/symbol_detection/utils/symbol_pruning_utils.py
# License: MIT (Microsoft Corporation)
"""
NMS-style pruning of overlapping symbols detected on a P&ID image.

Notes on changes from the original:
  - Imports updated to pid_pipeline.* paths.
  - Azure-specific `from logger_config import get_logger` replaced with
    standard-library `import logging` + `logging.getLogger(__name__)`.
"""

from __future__ import annotations

import logging
import time

from pid_pipeline.core.shapely_utils import bounding_box_to_polygon, is_high_overlap
from pid_pipeline.m4_symbol.label import Label

logger = logging.getLogger(__name__)


def prune_overlapping_symbols(
    symbols: list[Label],
    area_threshold: float,
) -> list[Label]:
    """Prune overlapping symbols using a score-aware NMS-style algorithm.

    Algorithm:
      1. Convert each symbol to a shapely.Polygon.
      2. Sort by polygon area in descending order — large boxes are
         considered first, so that a large box covering many small ones
         can be discarded in favor of the small ones.
      3. For each symbol i, compare against every later symbol j:
           - If they overlap above the threshold (in EITHER direction),
             keep the higher-scoring one and mark the other for pruning.
           - If symbol i itself loses to a later symbol j, mark i for
             pruning and immediately exit i's inner loop (i's other
             tentative prune marks are discarded).
      4. Return the input symbols filtered by the pruned-id set,
         preserving the original input order.

    :param symbols: The list of detected symbols.
    :param area_threshold: Minimum overlap ratio to qualify as "overlapping".
                           Passed through to is_high_overlap.
    :return: The pruned list of symbols.
    """
    logger.info('Starting to prune overlapping symbols')
    tic = time.perf_counter()

    # We sort the symbols by area so that we can prune the larger symbols first
    # We do this as a larger box can be over multiple smaller boxes and we want to keep the smaller boxes
    symbols_with_polygons = [(symbol, bounding_box_to_polygon(symbol)) for symbol in symbols]
    symbols_with_polygons = sorted(symbols_with_polygons, key=lambda x: x[1].area, reverse=True)
    symbols_pruned_ids: set[int] = set()
    for i, symbol_tuple in enumerate(symbols_with_polygons):
        iteration_prune_ids: set[int] = set()
        exited_early = False

        symbol, symbol_polygon = symbol_tuple
        starting_index = i + 1
        if starting_index >= len(symbols):
            break
        for compare_symbol_tuple in symbols_with_polygons[starting_index:]:
            compare_symbol, compare_symbol_polygon = compare_symbol_tuple
            if is_high_overlap(symbol_polygon, compare_symbol_polygon, area_threshold) or \
                    is_high_overlap(compare_symbol_polygon, symbol_polygon, area_threshold):
                if symbol.score >= compare_symbol.score:
                    iteration_prune_ids.add(compare_symbol.id)
                else:
                    symbols_pruned_ids.add(symbol.id)
                    exited_early = True
                    break

        if not exited_early:
            symbols_pruned_ids.update(iteration_prune_ids)

    toc = time.perf_counter()
    logger.info(f'Finished pruning overlapping symbols in {toc - tic:0.4f} seconds')

    symbols_filtered = [symbol for symbol in symbols if symbol.id not in symbols_pruned_ids]
    return symbols_filtered
