using System;
using System.Collections.Generic;
using frontend.Models.Diagram;

namespace frontend.ViewModels.Diagram;

/// <summary>
/// AI/backend 가 보낸 polyline 을 무시하고 노드 중심점 사이를 0°/90° 직각 경로로 재라우팅.
/// 노드 위치(X, Y) 는 그대로 유지 — Approach A (절대 좌표 + 직각 라우팅).
///
/// 정책:
///   - edge.From, edge.To 가 노드 dict 에 매칭되면 직각 라우팅 적용
///   - 한쪽이라도 매칭 안 되면 원본 segments 유지 (dangling pipe 보존)
///   - self-loop (from == to) 는 원본 유지
///   - 라우팅 형태: Z-shape (가로-세로-가로) — 중간 분기점이 두 노드의 중간 x 또는 중간 y
///     수평이 더 길면 horizontal-first, 수직이 더 길면 vertical-first
/// </summary>
internal static class OrthogonalEdgeRouter
{
    // 두 노드 중심점의 X 또는 Y "축 투영 차이" 임계값 (단위: 화면 픽셀).
    // 노드 간 거리가 아니라 단일 축 좌표 차이로, 1 px 이내면 같은 픽셀로 간주해
    // Z-shape 대신 단일 직선을 그린다. (예: 두 노드의 X 가 같고 Y 만 100 떨어진 경우 수직 단일선)
    // zero-distance (from==to / 중심점 완전 일치) 케이스는 RouteOne 상단에서 이미 가드됨.
    private const double AlignmentTolerance = 1.0d;

    public static IReadOnlyList<DiagramEdge> Route(
        IReadOnlyList<DiagramEdge> edges,
        IReadOnlyList<DiagramNode> nodes)
    {
        if (edges is null || edges.Count == 0)
        {
            return edges ?? Array.Empty<DiagramEdge>();
        }

        Dictionary<string, DiagramNode> nodeLookup = new(StringComparer.Ordinal);
        foreach (DiagramNode node in nodes)
        {
            if (!string.IsNullOrWhiteSpace(node.Id) && !nodeLookup.ContainsKey(node.Id))
            {
                nodeLookup[node.Id] = node;
            }
        }

        DiagramEdge[] result = new DiagramEdge[edges.Count];
        for (int i = 0; i < edges.Count; i++)
        {
            result[i] = RouteOne(edges[i], nodeLookup);
        }
        return result;
    }

    private static DiagramEdge RouteOne(DiagramEdge edge, Dictionary<string, DiagramNode> nodeLookup)
    {
        if (string.IsNullOrWhiteSpace(edge.From)
            || string.IsNullOrWhiteSpace(edge.To)
            || string.Equals(edge.From, edge.To, StringComparison.Ordinal)
            || !nodeLookup.TryGetValue(edge.From, out DiagramNode? fromNode)
            || !nodeLookup.TryGetValue(edge.To, out DiagramNode? toNode))
        {
            // 매칭 불가 → 원본 segments 그대로 유지
            return edge;
        }

        (double fromX, double fromY) = CenterOf(fromNode);
        (double toX, double toY) = CenterOf(toNode);
        IReadOnlyList<DiagramSegment> newSegments = BuildOrthogonalSegments(fromX, fromY, toX, toY);

        return new DiagramEdge
        {
            Id = edge.Id,
            From = edge.From,
            To = edge.To,
            Segments = newSegments,
            StrokeWidth = edge.StrokeWidth,
            Color = edge.Color,
            ZIndex = edge.ZIndex,
            RouteType = string.IsNullOrWhiteSpace(edge.RouteType) ? "orthogonal" : edge.RouteType,
            IsVisible = edge.IsVisible,
        };
    }

    private static (double X, double Y) CenterOf(DiagramNode node)
    {
        return (node.X + (node.Width / 2d), node.Y + (node.Height / 2d));
    }

    private static IReadOnlyList<DiagramSegment> BuildOrthogonalSegments(
        double fromX, double fromY, double toX, double toY)
    {
        bool sameX = Math.Abs(fromX - toX) <= AlignmentTolerance;
        bool sameY = Math.Abs(fromY - toY) <= AlignmentTolerance;

        // 한 축으로 이미 정렬돼 있으면 단일 직선
        if (sameX || sameY)
        {
            return new[] { Seg(fromX, fromY, toX, toY) };
        }

        // Z-shape: 중간 분기점을 두 점의 중간에 놓고 3 segment
        // 수평 거리가 더 길면 horizontal-first (가로 → 세로 → 가로)
        // 그렇지 않으면 vertical-first (세로 → 가로 → 세로)
        double dx = Math.Abs(toX - fromX);
        double dy = Math.Abs(toY - fromY);
        if (dx >= dy)
        {
            double midX = (fromX + toX) / 2d;
            return new[]
            {
                Seg(fromX, fromY, midX, fromY),
                Seg(midX, fromY, midX, toY),
                Seg(midX, toY, toX, toY),
            };
        }
        else
        {
            double midY = (fromY + toY) / 2d;
            return new[]
            {
                Seg(fromX, fromY, fromX, midY),
                Seg(fromX, midY, toX, midY),
                Seg(toX, midY, toX, toY),
            };
        }
    }

    private static DiagramSegment Seg(double x1, double y1, double x2, double y2)
    {
        return new DiagramSegment { X1 = x1, Y1 = y1, X2 = x2, Y2 = y2 };
    }
}
