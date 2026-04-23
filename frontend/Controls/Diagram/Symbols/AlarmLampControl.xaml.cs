using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace frontend.Controls.Diagram.Symbols;

public partial class AlarmLampControl : UserControl
{
    public static readonly DependencyProperty LampBrushProperty =
        DependencyProperty.Register(nameof(LampBrush), typeof(Brush), typeof(AlarmLampControl), new PropertyMetadata(Brushes.LimeGreen));

    public static readonly DependencyProperty DiameterProperty =
        DependencyProperty.Register(nameof(Diameter), typeof(double), typeof(AlarmLampControl), new PropertyMetadata(12d));

    public static readonly DependencyProperty CaptionProperty =
        DependencyProperty.Register(nameof(Caption), typeof(string), typeof(AlarmLampControl), new PropertyMetadata(string.Empty));

    public AlarmLampControl()
    {
        InitializeComponent();
    }

    public Brush LampBrush
    {
        get => (Brush)GetValue(LampBrushProperty);
        set => SetValue(LampBrushProperty, value);
    }

    public double Diameter
    {
        get => (double)GetValue(DiameterProperty);
        set => SetValue(DiameterProperty, value);
    }

    public string Caption
    {
        get => (string)GetValue(CaptionProperty);
        set => SetValue(CaptionProperty, value);
    }
}
