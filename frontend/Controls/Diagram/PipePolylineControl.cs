using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Shapes;
using frontend.Models.Diagram;

namespace frontend.Controls.Diagram;

public sealed class PipePolylineControl : Shape
{
    public static readonly DependencyProperty SegmentsProperty =
        DependencyProperty.Register(
            nameof(Segments),
            typeof(IReadOnlyList<DiagramSegment>),
            typeof(PipePolylineControl),
            new FrameworkPropertyMetadata(
                null,
                FrameworkPropertyMetadataOptions.AffectsMeasure | FrameworkPropertyMetadataOptions.AffectsRender));

    public IReadOnlyList<DiagramSegment>? Segments
    {
        get => (IReadOnlyList<DiagramSegment>?)GetValue(SegmentsProperty);
        set => SetValue(SegmentsProperty, value);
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
}
