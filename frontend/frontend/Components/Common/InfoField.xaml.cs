using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace frontend.Components.Common;

public partial class InfoField : UserControl
{
    public static readonly DependencyProperty LabelProperty =
        DependencyProperty.Register(nameof(Label), typeof(string), typeof(InfoField), new PropertyMetadata(string.Empty));

    public static readonly DependencyProperty ValueProperty =
        DependencyProperty.Register(nameof(Value), typeof(string), typeof(InfoField), new PropertyMetadata(string.Empty));

    public static readonly DependencyProperty ValueFontSizeProperty =
        DependencyProperty.Register(nameof(ValueFontSize), typeof(double), typeof(InfoField), new PropertyMetadata(16d));

    public static readonly DependencyProperty ValueFontWeightProperty =
        DependencyProperty.Register(nameof(ValueFontWeight), typeof(FontWeight), typeof(InfoField), new PropertyMetadata(FontWeights.Normal));

    public static readonly DependencyProperty ValueForegroundProperty =
        DependencyProperty.Register(nameof(ValueForeground), typeof(Brush), typeof(InfoField), new PropertyMetadata(null));

    public static readonly DependencyProperty ValueTextWrappingProperty =
        DependencyProperty.Register(nameof(ValueTextWrapping), typeof(TextWrapping), typeof(InfoField), new PropertyMetadata(TextWrapping.NoWrap));

    public InfoField()
    {
        InitializeComponent();
        SetResourceReference(ValueForegroundProperty, "PrimaryTextBrush");
    }

    public string Label
    {
        get => (string)GetValue(LabelProperty);
        set => SetValue(LabelProperty, value);
    }

    public string Value
    {
        get => (string)GetValue(ValueProperty);
        set => SetValue(ValueProperty, value);
    }

    public double ValueFontSize
    {
        get => (double)GetValue(ValueFontSizeProperty);
        set => SetValue(ValueFontSizeProperty, value);
    }

    public FontWeight ValueFontWeight
    {
        get => (FontWeight)GetValue(ValueFontWeightProperty);
        set => SetValue(ValueFontWeightProperty, value);
    }

    public Brush? ValueForeground
    {
        get => (Brush?)GetValue(ValueForegroundProperty);
        set => SetValue(ValueForegroundProperty, value);
    }

    public TextWrapping ValueTextWrapping
    {
        get => (TextWrapping)GetValue(ValueTextWrappingProperty);
        set => SetValue(ValueTextWrappingProperty, value);
    }
}
