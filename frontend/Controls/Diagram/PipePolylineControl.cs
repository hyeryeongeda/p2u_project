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
                foreach (DiagramSegment segment in Segments)
                {
                    context.BeginFigure(new Point(segment.X1, segment.Y1), false, false);
                    context.LineTo(new Point(segment.X2, segment.Y2), true, false);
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
}
