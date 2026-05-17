using System;
using System.Globalization;
using System.Windows.Data;
using System.Windows.Media;

namespace frontend.Controls.Diagram;

public sealed class RotationTransformConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        double angle = value switch
        {
            double doubleValue when double.IsFinite(doubleValue) => doubleValue,
            float floatValue when float.IsFinite(floatValue) => floatValue,
            int intValue => intValue,
            _ => 0d
        };

        return new RotateTransform(angle);
    }

    public object ConvertBack(object value, Type targetType, object parameter, CultureInfo culture)
    {
        throw new NotSupportedException();
    }
}
