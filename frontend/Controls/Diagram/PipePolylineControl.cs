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
                FrameworkPropertyMetadataOptions.AffectsMeasure | FrameworkPropertyMetadataOptions.AffectsRender,
                OnSegmentsChanged));

    public static readonly DependencyProperty HitStrokeThicknessProperty =
        DependencyProperty.Register(
            nameof(HitStrokeThickness),
            typeof(double),
            typeof(PipePolylineControl),
            new FrameworkPropertyMetadata(DefaultHitStrokeThickness));

    private Geometry? _cachedGeometry;
    private Pen? _cachedHitPen;
    private double _cachedHitThickness = double.NaN;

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

    private static void OnSegmentsChanged(DependencyObject d, DependencyPropertyChangedEventArgs e)
    {
        if (d is PipePolylineControl control)
        {
            control._cachedGeometry = null;
        }
    }

    protected override Geometry DefiningGeometry
    {
        get
        {
            // WPF 가 measure/render/hit-test 단계마다 이 속성을 여러 번 읽는다.
            // Segments 가 바뀌지 않는 한 같은 Geometry 재사용 — 수백 edge × 다단계 = N배 비용.
            if (_cachedGeometry is not null)
            {
                return _cachedGeometry;
            }

            StreamGeometry geometry = new();

            using (StreamGeometryContext context = geometry.Open())
            {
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
            }

            geometry.Freeze();
            _cachedGeometry = geometry;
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

        if (_cachedHitPen is null || _cachedHitThickness != hitThickness)
        {
            _cachedHitPen = new Pen(Brushes.Transparent, hitThickness);
            _cachedHitPen.Freeze();
            _cachedHitThickness = hitThickness;
        }

        return DefiningGeometry.StrokeContains(_cachedHitPen, hitTestParameters.HitPoint)
            ? new PointHitTestResult(this, hitTestParameters.HitPoint)
            : null;
    }

    private static bool IsSamePoint(Point first, Point second)
    {
        return Math.Abs(first.X - second.X) <= SegmentJoinTolerance
            && Math.Abs(first.Y - second.Y) <= SegmentJoinTolerance;
    }
}
