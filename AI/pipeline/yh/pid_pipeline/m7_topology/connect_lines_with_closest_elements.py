# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/connect_lines_with_closest_elements.py
# License: MIT (Microsoft Corporation)
"""
Connect lines with their closest text/line/symbol elements during graph
construction.

Iterates over line_connection_candidates (a dict produced by
create_line_connection_candidates) and adds the appropriate edges to
the topology graph. Text candidates also get a new 'l-t-{id}' line node
that bridges the text bbox to the original line.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Pydantic v1 `connected_line.dict()` replaced with v2 `model_dump()`
      (same migration as Day1 Step3 BoundingBox.copy → model_copy and
      Day3 Step5 LineSegment.dict → model_dump).
    - Algorithmic logic is unchanged.
"""

from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m6_ocr.text_recognized import TextRecognized
from pid_pipeline.m7_topology.create_lines import create_line_from_boundingbox
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType
from pid_pipeline.m7_topology.graph_service import GraphService


def connect_lines_with_closest_elements(
    graph: GraphService,
    line_connection_candidates: dict,
    all_text: list[TextRecognized],
    line_segments: list[LineSegment],
) -> GraphService:
    """
    Connect each line to its closest text/line/symbol candidate.

    Modifies the graph in place by:
        - Adding edges (line ↔ closest element)
        - For text candidates: also creating an 'l-t-{id}' bridge line node
          and setting `text_associated` on the original line node.

    :param graph: The GraphService to modify.
    :param line_connection_candidates: Dict[line_id, {start, end} candidates].
    :param all_text: List of all detected text items, indexed by text id.
    :param line_segments: List of all line segments, indexed by line id.
    :return: The same GraphService (modified in place).
    """
    seen_text_ids = set()
    for line_id in line_connection_candidates:
        candidates = line_connection_candidates[line_id]

        node_line_id = f'l-{line_id}'
        line = line_segments[int(line_id)]

        for candidate in candidates.values():
            if candidate is not None and candidate['type'] != GraphNodeType.unknown:
                if candidate['type'] == GraphNodeType.text:
                    text_id = candidate['node']

                    if text_id not in seen_text_ids:
                        text_info = all_text[int(text_id)]
                        connected_line = create_line_from_boundingbox(text_info, line)
                        connected_node_id = f'l-t-{text_id}'
                        dic = connected_line.model_dump()
                        dic['node_type'] = GraphNodeType.line
                        graph.add_node(connected_node_id, **dic)

                        # associating text with line
                        line_node = graph.get_node(node_line_id)
                        line_node['text_associated'] = text_info.text

                        seen_text_ids.add(text_id)
                    else:
                        connected_node_id = f'l-t-{text_id}'
                else:
                    if candidate['type'] == GraphNodeType.line:
                        candidate_type = 'l'
                    else:
                        candidate_type = 's'
                    element_id = candidate['node']
                    connected_node_id = f'{candidate_type}-{element_id}'
                graph.add_edge(node_line_id, connected_node_id)

    return graph
