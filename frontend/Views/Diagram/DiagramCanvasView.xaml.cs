using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Media3D;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using frontend.Controls.Diagram;
using frontend.ViewModels.Diagram;

namespace frontend.Views.Diagram;

public partial class DiagramCanvasView : UserControl
{
    public static readonly DependencyProperty ShowSelectionOverlayProperty =
        DependencyProperty.Register(
            nameof(ShowSelectionOverlay),
            typeof(bool),
            typeof(DiagramCanvasView),
            new PropertyMetadata(true));

    public static readonly DependencyProperty ShowLoadingOverlayProperty =
        DependencyProperty.Register(
            nameof(ShowLoadingOverlay),
            typeof(bool),
            typeof(DiagramCanvasView),
            new PropertyMetadata(true));

    private const int RotationAnimationMilliseconds = 180;
    private const double MinimumUsableViewportDimension = 1d;
    private const double ViewportSyncChangeThreshold = 2d;
    private const int MaxPostRenderInitialFitPasses = 4;

    private bool _isPanning;
    private bool _isPendingBlankLeftClick;
    private MouseButton? _activePanButton;
    private Point _pendingBlankLeftClickStart;
    private INotifyPropertyChanged? _observedRenderer;
    private double _lastRotationAngle;
    private bool _viewportSyncQueued;
    private bool _postRenderInitialFitQueued;
    private int _postRenderInitialFitPassCount;
    private double _lastSyncedViewportWidth;
    private double _lastSyncedViewportHeight;
    private double _lastSyncedViewportOriginX;
    private double _lastSyncedViewportOriginY;
    private double _viewportMeasurementOverrideWidth;
    private double _viewportMeasurementOverrideHeight;
    private double _viewportMeasurementOverrideOriginX;
    private double _viewportMeasurementOverrideOriginY;
    private bool _hasViewportMeasurementOverride;
    private string _pendingViewportSyncReason = "layout";

    public DiagramCanvasView()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
        IsVisibleChanged += OnIsVisibleChanged;
        Unloaded += OnUnloaded;
    }

    public bool ShowSelectionOverlay
    {
        get => (bool)GetValue(ShowSelectionOverlayProperty);
        set => SetValue(ShowSelectionOverlayProperty, value);
    }

    public bool ShowLoadingOverlay
    {
        get => (bool)GetValue(ShowLoadingOverlayProperty);
        set => SetValue(ShowLoadingOverlayProperty, value);
    }

    // PNG/PDF 저장 시 viewport(테두리·패딩·zoom/pan) 제외한 RenderWidth×RenderHeight 콘텐츠 캔버스.
    public FrameworkElement ContentCaptureTarget => DiagramContentCaptureRoot;

    public void SetViewportMeasurementOverride(
        double viewportWidth,
        double viewportHeight,
        double viewportOriginX = 0d,
        double viewportOriginY = 0d)
    {
        if (viewportWidth <= MinimumUsableViewportDimension
            || viewportHeight <= MinimumUsableViewportDimension
            || double.IsNaN(viewportWidth)
            || double.IsNaN(viewportHeight)
            || double.IsNaN(viewportOriginX)
            || double.IsNaN(viewportOriginY)
            || double.IsInfinity(viewportWidth)
            || double.IsInfinity(viewportHeight)
            || double.IsInfinity(viewportOriginX)
            || double.IsInfinity(viewportOriginY))
        {
            return;
        }

        if (_hasViewportMeasurementOverride
            && Math.Abs(viewportWidth - _viewportMeasurementOverrideWidth) < ViewportSyncChangeThreshold
            && Math.Abs(viewportHeight - _viewportMeasurementOverrideHeight) < ViewportSyncChangeThreshold
            && Math.Abs(viewportOriginX - _viewportMeasurementOverrideOriginX) < ViewportSyncChangeThreshold
            && Math.Abs(viewportOriginY - _viewportMeasurementOverrideOriginY) < ViewportSyncChangeThreshold)
        {
            return;
        }

        _hasViewportMeasurementOverride = true;
        _viewportMeasurementOverrideWidth = viewportWidth;
        _viewportMeasurementOverrideHeight = viewportHeight;
        _viewportMeasurementOverrideOriginX = viewportOriginX;
        _viewportMeasurementOverrideOriginY = viewportOriginY;
        _lastSyncedViewportWidth = 0d;
        _lastSyncedViewportHeight = 0d;
        _lastSyncedViewportOriginX = double.NaN;
        _lastSyncedViewportOriginY = double.NaN;
        QueueViewportSync("viewport-override");
    }

    private void OnUnloaded(object sender, RoutedEventArgs e)
    {
        if (_observedRenderer is not null)
        {
            _observedRenderer.PropertyChanged -= OnRendererPropertyChanged;
            _observedRenderer = null;
        }
    }

    private void OnViewportLoaded(object sender, RoutedEventArgs e)
    {
        QueueViewportSync("loaded");
    }

    private void OnViewportSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (!e.WidthChanged && !e.HeightChanged)
        {
            return;
        }

        QueueViewportSync("size-changed");
    }

    private void OnIsVisibleChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (e.NewValue is not true)
        {
            return;
        }

        ResetViewportSyncState();
        QueueViewportSync("visible-changed");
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

        DependencyObject? source = e.OriginalSource as DependencyObject;

        if (TryResolvePanButton(e, out MouseButton panButton)
            && !IsInteractiveElement(source))
        {
            Point cursor = e.GetPosition(ViewportRoot);
            BeginPan(renderer, cursor, panButton);
            e.Handled = true;
            return;
        }

        if (e.ChangedButton == MouseButton.Left
            && !IsInteractiveElement(source)
            && !IsSelectableDiagramElement(source))
        {
            BeginPendingBlankLeftClick(e.GetPosition(ViewportRoot));
            e.Handled = true;
        }
    }

    private void OnEdgeMouseEnter(object sender, MouseEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramEdgeViewModel edge })
        {
            renderer.SetHoveredEdge(edge.Id);
        }
    }

    private void OnEdgeMouseLeave(object sender, MouseEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramEdgeViewModel edge }
            && string.Equals(renderer.HoveredEdgeId, edge.Id, StringComparison.Ordinal))
        {
            renderer.SetHoveredEdge(null);
        }
    }

    private void OnEdgePreviewMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramEdgeViewModel edge })
        {
            renderer.SelectEdge(edge.Id);
            e.Handled = true;
        }
    }

    private void OnNodeMouseEnter(object sender, MouseEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramNodeViewModel node })
        {
            renderer.SetHoveredNode(node.Id);
        }
    }

    private void OnNodeMouseLeave(object sender, MouseEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramNodeViewModel node }
            && string.Equals(renderer.HoveredNodeId, node.Id, StringComparison.Ordinal))
        {
            renderer.SetHoveredNode(null);
        }
    }

    private void OnNodePreviewMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is DiagramRendererViewModel renderer
            && sender is FrameworkElement { DataContext: DiagramNodeViewModel node })
        {
            renderer.SelectNode(node.Id);
            e.Handled = true;
        }
    }

    private void OnViewportPreviewMouseMove(object sender, MouseEventArgs e)
    {
        if (_isPendingBlankLeftClick)
        {
            if (e.LeftButton != MouseButtonState.Pressed)
            {
                CancelPendingBlankLeftClick();
                UpdateIdleCursor(e.OriginalSource as DependencyObject);
                return;
            }

            Point pendingCursor = e.GetPosition(ViewportRoot);
            if (HasExceededDragThreshold(pendingCursor)
                && DataContext is DiagramRendererViewModel pendingRenderer)
            {
                Point start = _pendingBlankLeftClickStart;
                _isPendingBlankLeftClick = false;
                BeginPan(pendingRenderer, start, MouseButton.Left);
                pendingRenderer.UpdatePan(pendingCursor.X, pendingCursor.Y);
                e.Handled = true;
                return;
            }

            e.Handled = true;
            return;
        }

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
        if (_isPendingBlankLeftClick && e.ChangedButton == MouseButton.Left)
        {
            if (DataContext is DiagramRendererViewModel renderer)
            {
                renderer.ClearSelection();
            }

            CancelPendingBlankLeftClick();
            UpdateIdleCursor(e.OriginalSource as DependencyObject);
            e.Handled = true;
            return;
        }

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
        _isPendingBlankLeftClick = false;

        if (!_isPanning)
        {
            return;
        }

        FinishPan();
    }

    private void OnDataContextChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (_observedRenderer is not null)
        {
            _observedRenderer.PropertyChanged -= OnRendererPropertyChanged;
            _observedRenderer = null;
        }

        ResetViewportSyncState();
        CancelPendingBlankLeftClick();

        if (_isPanning)
        {
            FinishPan();
        }

        if (e.NewValue is DiagramRendererViewModel renderer)
        {
            _observedRenderer = renderer;
            _observedRenderer.PropertyChanged += OnRendererPropertyChanged;
            _lastRotationAngle = renderer.RotationAngle;
            DiagramRotationTransform.Angle = renderer.RotationAngle;
        }

        QueueViewportSync("data-context-changed");
    }

    private void OnRendererPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DiagramRendererViewModel.RotationAngle)
            && sender is DiagramRendererViewModel renderer)
        {
            AnimateDiagramRotation(renderer.RotationAngle);
        }
    }

    private void AnimateDiagramRotation(double targetAngle)
    {
        double from = _lastRotationAngle;
        double to = targetAngle;
        if (Math.Abs(from - 270d) < 0.1d && Math.Abs(to) < 0.1d)
        {
            to = 360d;
        }

        DoubleAnimation animation = new()
        {
            From = from,
            To = to,
            Duration = TimeSpan.FromMilliseconds(RotationAnimationMilliseconds),
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseInOut },
            FillBehavior = FillBehavior.Stop
        };

        animation.Completed += (_, _) =>
        {
            DiagramRotationTransform.Angle = targetAngle;
            _lastRotationAngle = targetAngle;
        };

        DiagramRotationTransform.BeginAnimation(RotateTransform.AngleProperty, animation, HandoffBehavior.SnapshotAndReplace);
    }

    private void BeginPendingBlankLeftClick(Point cursor)
    {
        if (_isPanning)
        {
            return;
        }

        _isPendingBlankLeftClick = true;
        _pendingBlankLeftClickStart = cursor;
        ViewportRoot.CaptureMouse();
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

    private void CancelPendingBlankLeftClick()
    {
        _isPendingBlankLeftClick = false;

        if (!_isPanning && ViewportRoot.IsMouseCaptured)
        {
            ViewportRoot.ReleaseMouseCapture();
        }
    }

    private void QueueViewportSync(string reason)
    {
        _pendingViewportSyncReason = reason;
        if (_viewportSyncQueued)
        {
            return;
        }

        _viewportSyncQueued = true;
        Dispatcher.BeginInvoke(
            new Action(() =>
            {
                _viewportSyncQueued = false;
                string reason = _pendingViewportSyncReason;
                SyncViewportToViewModel(reason);
                QueuePostRenderInitialFit(reason);
            }),
            DispatcherPriority.Loaded);
    }

    public bool RequestViewportFit(string reason, bool forceResetToFit)
    {
        if (!IsActiveViewport())
        {
            return false;
        }

        string requestReason = string.IsNullOrWhiteSpace(reason)
            ? "requested"
            : reason;

        ViewportRoot.UpdateLayout();
        SyncViewportToViewModel("requested:" + requestReason);

        Dispatcher.BeginInvoke(
            new Action(() =>
            {
                if (!IsActiveViewport())
                {
                    return;
                }

                ViewportRoot.UpdateLayout();
                SyncViewportToViewModel("requested-render:" + requestReason);

                Dispatcher.BeginInvoke(
                    new Action(() =>
                    {
                        if (!IsActiveViewport())
                        {
                            return;
                        }

                        ViewportRoot.UpdateLayout();
                        SyncViewportToViewModel("requested-idle:" + requestReason);

                        if (DataContext is DiagramRendererViewModel renderer)
                        {
                            if (forceResetToFit)
                            {
                                renderer.ResetToFit();
                            }
                            else
                            {
                                renderer.RequestViewportSettledFit("requested-idle:" + requestReason);
                            }
                        }
                    }),
                    DispatcherPriority.ContextIdle);
            }),
            DispatcherPriority.Render);

        return true;
    }

    private void SyncViewportToViewModel(string reason)
    {
        if (_hasViewportMeasurementOverride)
        {
            SyncViewportToViewModel(
                _viewportMeasurementOverrideWidth,
                _viewportMeasurementOverrideHeight,
                _viewportMeasurementOverrideOriginX,
                _viewportMeasurementOverrideOriginY,
                reason);
            return;
        }

        SyncViewportToViewModel(ViewportRoot.ActualWidth, ViewportRoot.ActualHeight, 0d, 0d, reason);
    }

    private void SyncViewportToViewModel(
        double viewportWidth,
        double viewportHeight,
        double viewportOriginX,
        double viewportOriginY,
        string reason)
    {
        if (!IsActiveViewport())
        {
            return;
        }

        if (viewportWidth <= MinimumUsableViewportDimension
            || viewportHeight <= MinimumUsableViewportDimension)
        {
            return;
        }

        if (DataContext is DiagramRendererViewModel renderer)
        {
            bool hasMeaningfulChange = HasMeaningfulViewportChange(
                viewportWidth,
                viewportHeight,
                viewportOriginX,
                viewportOriginY);
            if (hasMeaningfulChange || !renderer.IsInitialFitReady)
            {
                _lastSyncedViewportWidth = viewportWidth;
                _lastSyncedViewportHeight = viewportHeight;
                _lastSyncedViewportOriginX = viewportOriginX;
                _lastSyncedViewportOriginY = viewportOriginY;
                renderer.UpdateViewportSize(viewportWidth, viewportHeight, viewportOriginX, viewportOriginY, reason);
            }
        }
    }

    private void QueuePostRenderInitialFit(string reason)
    {
        if (_postRenderInitialFitQueued
            || _postRenderInitialFitPassCount >= MaxPostRenderInitialFitPasses
            || DataContext is not DiagramRendererViewModel
            || !IsActiveViewport())
        {
            return;
        }

        _postRenderInitialFitQueued = true;
        _postRenderInitialFitPassCount++;

        Dispatcher.BeginInvoke(
            new Action(() =>
            {
                if (!IsActiveViewport())
                {
                    _postRenderInitialFitQueued = false;
                    return;
                }

                string renderReason = "post-render:" + reason;
                SyncViewportToViewModel(renderReason);

                Dispatcher.BeginInvoke(
                    new Action(() =>
                    {
                        _postRenderInitialFitQueued = false;
                        if (!IsActiveViewport())
                        {
                            return;
                        }

                        string idleReason = "context-idle:" + reason;
                        SyncViewportToViewModel(idleReason);

                        if (DataContext is DiagramRendererViewModel renderer)
                        {
                            renderer.RequestViewportSettledFit(idleReason);
                        }
                    }),
                    DispatcherPriority.ContextIdle);
            }),
            DispatcherPriority.Render);
    }

    private bool HasMeaningfulViewportChange(
        double viewportWidth,
        double viewportHeight,
        double viewportOriginX,
        double viewportOriginY)
    {
        return Math.Abs(viewportWidth - _lastSyncedViewportWidth) >= ViewportSyncChangeThreshold
            || Math.Abs(viewportHeight - _lastSyncedViewportHeight) >= ViewportSyncChangeThreshold
            || Math.Abs(viewportOriginX - _lastSyncedViewportOriginX) >= ViewportSyncChangeThreshold
            || Math.Abs(viewportOriginY - _lastSyncedViewportOriginY) >= ViewportSyncChangeThreshold;
    }

    private void ResetViewportSyncState()
    {
        _viewportSyncQueued = false;
        _postRenderInitialFitQueued = false;
        _postRenderInitialFitPassCount = 0;
        _lastSyncedViewportWidth = 0d;
        _lastSyncedViewportHeight = 0d;
        _lastSyncedViewportOriginX = double.NaN;
        _lastSyncedViewportOriginY = double.NaN;
    }

    private bool IsActiveViewport()
    {
        return IsVisible
            && ViewportRoot.IsVisible
            && Visibility == Visibility.Visible
            && ViewportRoot.Visibility == Visibility.Visible;
    }

    private bool HasExceededDragThreshold(Point cursor)
    {
        return Math.Abs(cursor.X - _pendingBlankLeftClickStart.X) >= SystemParameters.MinimumHorizontalDragDistance
            || Math.Abs(cursor.Y - _pendingBlankLeftClickStart.Y) >= SystemParameters.MinimumVerticalDragDistance;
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

    private static bool IsSelectableDiagramElement(DependencyObject? source)
    {
        DependencyObject? current = source;
        while (current is not null)
        {
            if (current is PipePolylineControl)
            {
                return true;
            }

            if (current is FrameworkElement { DataContext: DiagramEdgeViewModel or DiagramNodeViewModel })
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
