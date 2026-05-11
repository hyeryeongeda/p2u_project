using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Shapes;
using frontend.Models.Diagram;

namespace frontend.Controls.Diagram;

public sealed class PipePolylineControl : Shape
{
    private const double DefaultHitStrokeThickness = 12d;
    private const double SegmentJoinTolerance = 0.75d;

    public static readonly DependencyProperty SegmentsProperty =
        DependencyProperty.Register(
            nameof(Segments),
            typeof(IReadOnlyList<DiagramSegment>),
            typeof(PipePolylineControl),
            new FrameworkPropertyMetadata(
                null,
                FrameworkPropertyMetadataOptions.AffectsMeasure | FrameworkPropertyMetadataOptions.AffectsRender));

    public static readonly DependencyProperty HitStrokeThicknessProperty =
        DependencyProperty.Register(
            nameof(HitStrokeThickness),
            typeof(double),
            typeof(PipePolylineControl),
            new FrameworkPropertyMetadata(DefaultHitStrokeThickness));

    public IReadOnlyList<DiagramSegment>? Segments
    {
        get => (IReadOnlyList<DiagramSegment>?)GetValue(SegmentsProperty);
        set => SetValue(SegmentsProperty, value);
    }

    public double HitStrokeThickness
    {
        get => (double)GetValue(HitStrokeThicknessProperty);
        set => SetValue(HitStrokeThicknessProperty, value);
    }

    protected override Geometry DefiningGeometry
    {
        get
        {
            StreamGeometry geometry = new();

            using StreamGeometryContext context = geometry.Open();
            if (Segments is { Count: > 0 })
            {
                Point? currentEnd = null;
                foreach (DiagramSegment segment in Segments)
                {
                    Point start = new(segment.X1, segment.Y1);
                    Point end = new(segment.X2, segment.Y2);

                    if (currentEnd is null)
                    {
                        context.BeginFigure(start, false, false);
                        context.LineTo(end, true, false);
                        currentEnd = end;
                        continue;
                    }

                    Point previousEnd = currentEnd.Value;
                    if (IsSamePoint(previousEnd, start))
                    {
                        context.LineTo(end, true, false);
                        currentEnd = end;
                    }
                    else if (IsSamePoint(previousEnd, end))
                    {
                        context.LineTo(start, true, false);
                        currentEnd = start;
                    }
                    else
                    {
                        context.BeginFigure(start, false, false);
                        context.LineTo(end, true, false);
                        currentEnd = end;
                    }
                }
            }

            geometry.Freeze();
            return geometry;
        }
    }

    protected override HitTestResult? HitTestCore(PointHitTestParameters hitTestParameters)
    {
        if (Segments is not { Count: > 0 })
        {
            return null;
        }

        double hitThickness = double.IsFinite(HitStrokeThickness)
            ? Math.Max(StrokeThickness, HitStrokeThickness)
            : Math.Max(StrokeThickness, DefaultHitStrokeThickness);

        if (hitThickness <= 0d)
        {
            return null;
        }

        Pen hitPen = new(Brushes.Transparent, hitThickness);
        return DefiningGeometry.StrokeContains(hitPen, hitTestParameters.HitPoint)
            ? new PointHitTestResult(this, hitTestParameters.HitPoint)
            : null;
    }

    private static bool IsSamePoint(Point first, Point second)
    {
        return Math.Abs(first.X - second.X) <= SegmentJoinTolerance
            && Math.Abs(first.Y - second.Y) <= SegmentJoinTolerance;
    }
}
