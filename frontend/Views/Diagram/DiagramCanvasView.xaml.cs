using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Media3D;
using frontend.ViewModels.Diagram;

namespace frontend.Views.Diagram;

public partial class DiagramCanvasView : UserControl
{
    private bool _isPanning;

    public DiagramCanvasView()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
    }

    public void SetCaptureChromeVisible(bool isVisible)
    {
        ViewportToolbar.Visibility = isVisible ? Visibility.Visible : Visibility.Collapsed;
    }

    private void OnViewportLoaded(object sender, RoutedEventArgs e)
    {
        SyncViewportToViewModel();
    }

    private void OnViewportSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (!e.WidthChanged && !e.HeightChanged)
        {
            return;
        }

        SyncViewportToViewModel(e.NewSize.Width, e.NewSize.Height);
    }

    private void OnViewportPreviewMouseWheel(object sender, MouseWheelEventArgs e)
    {
        if (DataContext is not DiagramRendererViewModel renderer)
        {
            return;
        }

        Point cursor = e.GetPosition(ViewportRoot);
        renderer.ZoomAt(cursor.X, cursor.Y, e.Delta);
        e.Handled = true;
    }

    private void OnViewportPreviewMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is not DiagramRendererViewModel renderer)
        {
            return;
        }

        if (IsInteractiveElement(e.OriginalSource as DependencyObject))
        {
            return;
        }

        Point cursor = e.GetPosition(ViewportRoot);
        _isPanning = ViewportRoot.CaptureMouse();
        if (!_isPanning)
        {
            return;
        }

        renderer.BeginPan(cursor.X, cursor.Y);
        ViewportRoot.Cursor = Cursors.SizeAll;
        e.Handled = true;
    }

    private void OnViewportPreviewMouseMove(object sender, MouseEventArgs e)
    {
        if (!_isPanning || DataContext is not DiagramRendererViewModel renderer)
        {
            return;
        }

        Point cursor = e.GetPosition(ViewportRoot);
        renderer.UpdatePan(cursor.X, cursor.Y);
        e.Handled = true;
    }

    private void OnViewportPreviewMouseLeftButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (!_isPanning)
        {
            return;
        }

        FinishPan();
        e.Handled = true;
    }

    private void OnViewportLostMouseCapture(object sender, MouseEventArgs e)
    {
        if (!_isPanning)
        {
            return;
        }

        FinishPan();
    }

    private void OnDataContextChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (_isPanning)
        {
            FinishPan();
        }

        SyncViewportToViewModel();
    }

    private void SyncViewportToViewModel()
    {
        SyncViewportToViewModel(ViewportRoot.ActualWidth, ViewportRoot.ActualHeight);
    }

    private void SyncViewportToViewModel(double viewportWidth, double viewportHeight)
    {
        if (DataContext is DiagramRendererViewModel renderer)
        {
            renderer.UpdateViewportSize(viewportWidth, viewportHeight);
        }
    }

    private void FinishPan()
    {
        if (DataContext is DiagramRendererViewModel renderer)
        {
            renderer.EndPan();
        }

        _isPanning = false;
        ViewportRoot.Cursor = null;

        if (ViewportRoot.IsMouseCaptured)
        {
            ViewportRoot.ReleaseMouseCapture();
        }
    }

    private static bool IsInteractiveElement(DependencyObject? source)
    {
        DependencyObject? current = source;
        while (current is not null)
        {
            if (current is ButtonBase)
            {
                return true;
            }

            current = current switch
            {
                Visual visual => VisualTreeHelper.GetParent(visual),
                Visual3D visual3D => VisualTreeHelper.GetParent(visual3D),
                FrameworkContentElement contentElement => contentElement.Parent,
                _ => null,
            };
        }

        return false;
    }
}
