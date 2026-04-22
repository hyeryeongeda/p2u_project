using System;
using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Diagram;

namespace frontend.Controls.Diagram;

public sealed class SymbolTemplateSelector : DataTemplateSelector
{
    public DataTemplate? TankTemplate { get; set; }

    public DataTemplate? ValveTemplate { get; set; }

    public DataTemplate? DefaultTemplate { get; set; }

    public override DataTemplate? SelectTemplate(object item, DependencyObject container)
    {
        if (item is not DiagramNodeViewModel node)
        {
            return DefaultTemplate;
        }

        string key = (node.TemplateKey ?? node.NodeType ?? string.Empty).Trim().ToLowerInvariant();

        if (key.Contains("tank", StringComparison.Ordinal))
        {
            return TankTemplate ?? DefaultTemplate;
        }

        if (key.Contains("valve", StringComparison.Ordinal))
        {
            return ValveTemplate ?? DefaultTemplate;
        }

        return DefaultTemplate;
    }
}
