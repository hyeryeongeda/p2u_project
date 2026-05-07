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
    private MouseButton? _activePanButton;

    public DiagramCanvasView()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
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

    private void OnViewportPreviewMouseDown(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is not DiagramRendererViewModel renderer)
        {
            return;
        }

        if (!TryResolvePanButton(e, out MouseButton panButton)
            || IsInteractiveElement(e.OriginalSource as DependencyObject))
        {
            return;
        }

        Point cursor = e.GetPosition(ViewportRoot);
        BeginPan(renderer, cursor, panButton);
        e.Handled = true;
    }

    private void OnViewportPreviewMouseMove(object sender, MouseEventArgs e)
    {
        if (!_isPanning)
        {
            UpdateIdleCursor(e.OriginalSource as DependencyObject);
            return;
        }

        if (DataContext is not DiagramRendererViewModel renderer)
        {
            return;
        }

        if (!IsActivePanButtonPressed(e))
        {
            FinishPan();
            UpdateIdleCursor(e.OriginalSource as DependencyObject);
            return;
        }

        Point cursor = e.GetPosition(ViewportRoot);
        renderer.UpdatePan(cursor.X, cursor.Y);
        e.Handled = true;
    }

    private void OnViewportPreviewMouseUp(object sender, MouseButtonEventArgs e)
    {
        if (!_isPanning)
        {
            UpdateIdleCursor(e.OriginalSource as DependencyObject);
            return;
        }

        if (_activePanButton == e.ChangedButton)
        {
            FinishPan();
            UpdateIdleCursor(e.OriginalSource as DependencyObject);
            e.Handled = true;
        }
    }

    private void OnViewportMouseLeave(object sender, MouseEventArgs e)
    {
        if (!_isPanning)
        {
            ViewportRoot.Cursor = null;
        }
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

    private void BeginPan(DiagramRendererViewModel renderer, Point cursor, MouseButton panButton)
    {
        if (_isPanning)
        {
            FinishPan();
        }

        _isPanning = ViewportRoot.CaptureMouse();
        if (!_isPanning)
        {
            return;
        }

        _activePanButton = panButton;
        renderer.BeginPan(cursor.X, cursor.Y);
        ViewportRoot.Cursor = Cursors.SizeAll;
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
        _activePanButton = null;
        ViewportRoot.Cursor = null;

        if (ViewportRoot.IsMouseCaptured)
        {
            ViewportRoot.ReleaseMouseCapture();
        }
    }

    private static bool TryResolvePanButton(MouseButtonEventArgs e, out MouseButton panButton)
    {
        if (e.ChangedButton == MouseButton.Middle)
        {
            panButton = MouseButton.Middle;
            return true;
        }

        if (e.ChangedButton == MouseButton.Left && Keyboard.IsKeyDown(Key.Space))
        {
            panButton = MouseButton.Left;
            return true;
        }

        panButton = MouseButton.Left;
        return false;
    }

    private bool IsActivePanButtonPressed(MouseEventArgs e)
    {
        return _activePanButton switch
        {
            MouseButton.Middle => e.MiddleButton == MouseButtonState.Pressed,
            MouseButton.Left => e.LeftButton == MouseButtonState.Pressed,
            _ => false,
        };
    }

    private void UpdateIdleCursor(DependencyObject? source)
    {
        if (_isPanning)
        {
            return;
        }

        ViewportRoot.Cursor = Keyboard.IsKeyDown(Key.Space) && !IsInteractiveElement(source)
            ? Cursors.Hand
            : null;
    }

    private static bool IsInteractiveElement(DependencyObject? source)
    {
        DependencyObject? current = source;
        while (current is not null)
        {
            if (current is ButtonBase or TextBoxBase or RangeBase or Selector)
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
