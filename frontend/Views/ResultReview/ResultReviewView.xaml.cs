using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using frontend.Views.Diagram;
using frontend.ViewModels.Workflow;
using Microsoft.Win32;

namespace frontend.Views.ResultReview;

public partial class ResultReviewView : UserControl
{
    private const double DiagramHostMinHeight = 320d;
    private const double DiagramHostMaxHeight = 1400d;
    private const double FullScreenDiagramHostMaxHeight = 3200d;
    private const double DiagramHostMinWidth = 320d;
    private const double DiagramHostMaxWidth = 2800d;
    private const double FullScreenDiagramHostMaxWidth = 5600d;
    private const double DiagramHostHeightChangeEpsilon = 0.5d;
    private const double DiagramVisibleViewportBottomMargin = 28d;
    private const double MinimumSettledDiagramHostDimension = 100d;
    private const double DiagramAspectRatioChangeEpsilon = 0.001d;
    private const int MaxInitialDiagramFitAttempts = 4;

    private INotifyPropertyChanged? _observedViewModel;
    private Window? _hostWindow;
    private bool _isFullScreenFitScheduled;
    private bool _isInitialDiagramFitScheduled;
    private int _fullScreenFitRetryCount;
    private int _initialDiagramFitAttemptCount;
    private bool _hasLockedDiagramViewportSize;
    private double _lockedDiagramHostWidth;
    private double _lockedDiagramHostHeight;
    private double _lockedDiagramAspectRatio = double.NaN;

    public ResultReviewView()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
        Loaded += OnLoaded;
        Unloaded += OnUnloaded;
    }

    private void OnLoaded(object sender, RoutedEventArgs e)
    {
        AttachWindowPreviewKeyDown();
        ScheduleDiagramHostHeightUpdate();
    }

    private void OnDataContextChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (_observedViewModel is not null)
        {
            _observedViewModel.PropertyChanged -= OnViewModelPropertyChanged;
            _observedViewModel = null;
        }

        if (e.NewValue is INotifyPropertyChanged notifying)
        {
            _observedViewModel = notifying;
            _observedViewModel.PropertyChanged += OnViewModelPropertyChanged;
        }

        ResetInitialDiagramFitState();
        ResetDiagramViewportSizeLock();
        ScheduleDiagramHostHeightUpdate();
    }

    private void OnUnloaded(object sender, RoutedEventArgs e)
    {
        DetachWindowPreviewKeyDown();

        if (_observedViewModel is not null)
        {
            _observedViewModel.PropertyChanged -= OnViewModelPropertyChanged;
            _observedViewModel = null;
        }
    }

    private void OnViewModelPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(ResultReviewViewModel.DiagramRenderer))
        {
            ResetInitialDiagramFitState();
            ResetDiagramViewportSizeLock();
        }

        if (e.PropertyName is nameof(ResultReviewViewModel.DiagramRenderer)
            or nameof(ResultReviewViewModel.DiagramAspectRatio)
            or nameof(ResultReviewViewModel.HasDiagramRenderer))
        {
            if (e.PropertyName == nameof(ResultReviewViewModel.DiagramAspectRatio))
            {
                ResetDiagramViewportSizeLock();
            }

            ScheduleDiagramHostHeightUpdate();
        }

        if (e.PropertyName == nameof(ResultReviewViewModel.IsDiagramFullScreen)
            && DataContext is ResultReviewViewModel viewModel)
        {
            if (viewModel.IsDiagramFullScreen)
            {
                ScheduleFullScreenFitToScreen();
            }
            else
            {
                ScheduleDiagramHostHeightUpdate();
            }
        }
    }

    private void AttachWindowPreviewKeyDown()
    {
        Window? window = Window.GetWindow(this);
        if (ReferenceEquals(_hostWindow, window))
        {
            return;
        }

        DetachWindowPreviewKeyDown();
        _hostWindow = window;

        if (_hostWindow is not null)
        {
            _hostWindow.PreviewKeyDown += OnHostWindowPreviewKeyDown;
            _hostWindow.SizeChanged += OnHostWindowSizeChanged;
        }
    }

    private void DetachWindowPreviewKeyDown()
    {
        if (_hostWindow is not null)
        {
            _hostWindow.PreviewKeyDown -= OnHostWindowPreviewKeyDown;
            _hostWindow.SizeChanged -= OnHostWindowSizeChanged;
            _hostWindow = null;
        }
    }

    private void OnHostWindowSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (e.WidthChanged || e.HeightChanged)
        {
            ScheduleDiagramHostHeightUpdate();
        }
    }

    private void OnHostWindowPreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key != Key.Escape)
        {
            return;
        }

        if (DataContext is ResultReviewViewModel { IsDiagramFullScreen: true } viewModel
            && viewModel.ExitDiagramFullScreenCommand.CanExecute(null))
        {
            viewModel.ExitDiagramFullScreenCommand.Execute(null);
            e.Handled = true;
        }
    }

    private void OnDiagramHostSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (e.HeightChanged)
        {
            UpdateDiagramHostViewportOffset();
            ScheduleInitialDiagramFitAfterHostSettled();
        }
    }

    private void OnDiagramVisibleViewportLoaded(object sender, RoutedEventArgs e)
    {
        ScheduleDiagramHostHeightUpdate();
    }

    private void OnDiagramVisibleViewportSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (e.WidthChanged)
        {
            UpdateDiagramHostHeight();
            return;
        }

        if (e.HeightChanged)
        {
            UpdateDiagramHostViewportOffset();
        }
    }

    private void OnResultReviewScrollChanged(object sender, ScrollChangedEventArgs e)
    {
        if (e.ViewportWidthChange != 0d
            || e.ViewportHeightChange != 0d
            || e.ExtentHeightChange != 0d)
        {
            ScheduleDiagramHostHeightUpdate();
        }
    }

    private void OnDiagramFullScreenOverlayLoaded(object sender, RoutedEventArgs e)
    {
        if (DataContext is ResultReviewViewModel { IsDiagramFullScreen: true })
        {
            ScheduleFullScreenFitToScreen();
        }
    }

    private void OnDiagramFullScreenOverlaySizeChanged(object sender, SizeChangedEventArgs e)
    {
        if ((!e.WidthChanged && !e.HeightChanged)
            || DataContext is not ResultReviewViewModel { IsDiagramFullScreen: true })
        {
            return;
        }

        ScheduleFullScreenFitToScreen();
    }

    private void OnFullScreenDiagramViewportSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if ((!e.WidthChanged && !e.HeightChanged)
            || DataContext is not ResultReviewViewModel { IsDiagramFullScreen: true })
        {
            return;
        }

        UpdateFullScreenDiagramHostHeight();
        ScheduleFullScreenFitToScreen();
    }

    private void OnFullScreenDiagramHostSizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (e.HeightChanged)
        {
            UpdateFullScreenDiagramHostViewportOffset();
            ScheduleFullScreenFitToScreen();
        }
    }

    private void ScheduleDiagramHostHeightUpdate()
    {
        // 레이아웃이 한 번 안정된 뒤 적용해 ActualWidth가 결정되도록 한다.
        Dispatcher.BeginInvoke(new Action(UpdateDiagramHostHeight), DispatcherPriority.Loaded);
    }

    private void UpdateDiagramHostHeight()
    {
        Border? viewport = DiagramVisibleViewportBorder;
        Border? host = DiagramHostBorder;
        if (viewport is null || host is null)
        {
            return;
        }

        double width = ResolveDiagramHostReferenceWidth(viewport);
        if (width <= 0d)
        {
            return;
        }

        double aspectRatio = (DataContext as ResultReviewViewModel)?.DiagramAspectRatio ?? (16d / 9d);
        if (aspectRatio <= 0d || double.IsNaN(aspectRatio) || double.IsInfinity(aspectRatio))
        {
            return;
        }

        if (_hasLockedDiagramViewportSize
            && Math.Abs(_lockedDiagramAspectRatio - aspectRatio) > DiagramAspectRatioChangeEpsilon)
        {
            ResetDiagramViewportSizeLock();
        }

        double maxHostWidth = ResolveDiagramHostMaxWidth(width);
        double targetHostWidth = Math.Max(width, ResolveDynamicHostWidth(viewport, aspectRatio, maxHostWidth));
        targetHostWidth = Math.Clamp(targetHostWidth, DiagramHostMinWidth, maxHostWidth);
        double targetHostHeight = Math.Clamp(targetHostWidth / aspectRatio, DiagramHostMinHeight, DiagramHostMaxHeight);

        if (_hasLockedDiagramViewportSize)
        {
            targetHostWidth = Math.Max(targetHostWidth, _lockedDiagramHostWidth);
            targetHostHeight = Math.Max(targetHostHeight, _lockedDiagramHostHeight);
        }

        double targetViewportHeight = ResolveVisibleDiagramViewportHeight(viewport, targetHostHeight);

        bool hostHeightChanged = SetHeightIfChanged(host, targetHostHeight);
        bool hostWidthChanged = SetWidthIfChanged(host, targetHostWidth);
        bool viewportHeightChanged = SetHeightIfChanged(viewport, targetViewportHeight);

        _hasLockedDiagramViewportSize = true;
        _lockedDiagramHostWidth = targetHostWidth;
        _lockedDiagramHostHeight = targetHostHeight;
        _lockedDiagramAspectRatio = aspectRatio;

        UpdateDiagramHostViewportOffset();

        if (!hostHeightChanged && !viewportHeightChanged && !hostWidthChanged)
        {
            ScheduleInitialDiagramFitAfterHostSettled();
            return;
        }

        ScheduleInitialDiagramFitAfterHostSettled();
    }

    private static double ResolveDiagramHostReferenceWidth(FrameworkElement viewport)
    {
        double viewportWidth = viewport.ActualWidth;
        double displayMaxWidth = ResolveCurrentDisplayMaxWidth();
        return Math.Max(viewportWidth, displayMaxWidth);
    }

    private static double ResolveCurrentDisplayMaxWidth()
    {
        double workAreaWidth = SystemParameters.WorkArea.Width;
        double primaryScreenWidth = SystemParameters.PrimaryScreenWidth;

        if (IsFinitePositive(workAreaWidth) && IsFinitePositive(primaryScreenWidth))
        {
            return Math.Max(workAreaWidth, primaryScreenWidth);
        }

        if (IsFinitePositive(workAreaWidth))
        {
            return workAreaWidth;
        }

        return IsFinitePositive(primaryScreenWidth) ? primaryScreenWidth : DiagramHostMinWidth;
    }

    private static double ResolveDiagramHostMaxWidth(double referenceWidth)
    {
        return Math.Max(DiagramHostMaxWidth, referenceWidth);
    }

    private static bool IsFinitePositive(double value)
    {
        return value > 0d && !double.IsNaN(value) && !double.IsInfinity(value);
    }

    private double ResolveDynamicHostWidth(FrameworkElement viewport, double aspectRatio, double maxHostWidth)
    {
        double visibleHeight = ResolveAvailableVisibleHeight(viewport);
        if (double.IsNaN(visibleHeight) || visibleHeight <= 0d)
        {
            return maxHostWidth;
        }
        return Math.Clamp(visibleHeight * aspectRatio, DiagramHostMinWidth, maxHostWidth);
    }

    private double ResolveVisibleDiagramViewportHeight(FrameworkElement viewport, double hostHeight)
    {
        double visibleHeight = ResolveAvailableVisibleHeight(viewport);
        if (visibleHeight <= 0d || double.IsNaN(visibleHeight) || double.IsInfinity(visibleHeight))
        {
            return hostHeight;
        }

        double minHeight = Math.Min(DiagramHostMinHeight, hostHeight);
        double maxHeight = Math.Min(DiagramHostMaxHeight, Math.Max(minHeight, hostHeight));
        return Math.Clamp(visibleHeight, minHeight, maxHeight);
    }

    private double ResolveAvailableVisibleHeight(FrameworkElement viewport)
    {
        FrameworkElement visibleRoot = ResultReviewScrollViewer;
        double viewportHeight = ResultReviewScrollViewer.ViewportHeight;

        if (viewportHeight <= 0d || double.IsNaN(viewportHeight) || double.IsInfinity(viewportHeight))
        {
            visibleRoot = this;
            viewportHeight = ActualHeight;
        }

        if (viewportHeight <= 0d || double.IsNaN(viewportHeight) || double.IsInfinity(viewportHeight))
        {
            return double.NaN;
        }

        try
        {
            Point topLeft = viewport.TransformToAncestor(visibleRoot).Transform(new Point(0d, 0d));
            double bottomInset = DiagramVisibleViewportBottomMargin + viewport.Margin.Bottom;
            return Math.Max(1d, viewportHeight - topLeft.Y - bottomInset);
        }
        catch (InvalidOperationException)
        {
            return double.NaN;
        }
    }

    private static bool SetHeightIfChanged(FrameworkElement element, double height)
    {
        double currentHeight = double.IsNaN(element.Height) ? element.ActualHeight : element.Height;
        if (Math.Abs(currentHeight - height) <= DiagramHostHeightChangeEpsilon)
        {
            return false;
        }

        element.Height = height;
        return true;
    }

    private static bool SetWidthIfChanged(FrameworkElement element, double width)
    {
        double currentWidth = double.IsNaN(element.Width) ? element.ActualWidth : element.Width;
        if (Math.Abs(currentWidth - width) <= DiagramHostHeightChangeEpsilon)
        {
            return false;
        }

        element.Width = width;
        return true;
    }

    private void UpdateDiagramHostViewportOffset()
    {
        // Outer 크기는 유지하고, inner host 를 outer 의 보이는 영역 중앙에 둔다.
        // Canvas 는 자식의 HorizontalAlignment 를 무시하므로 TranslateTransform 으로 처리.
        Border? viewport = DiagramVisibleViewportBorder;
        Border? host = DiagramHostBorder;
        if (viewport is not null && host is not null)
        {
            double outerWidth = viewport.ActualWidth;
            double outerHeight = viewport.ActualHeight;
            double innerWidth = double.IsNaN(host.Width) ? host.ActualWidth : host.Width;
            double innerHeight = double.IsNaN(host.Height) ? host.ActualHeight : host.Height;
            DiagramHostViewportTranslate.X = (outerWidth > 0d && innerWidth > 0d)
                ? (outerWidth - innerWidth) / 2d
                : 0d;
            DiagramHostViewportTranslate.Y = (outerHeight > 0d && innerHeight > 0d)
                ? (outerHeight - innerHeight) / 2d
                : 0d;
        }
        else
        {
            DiagramHostViewportTranslate.X = 0d;
            DiagramHostViewportTranslate.Y = 0d;
        }
        SyncDiagramCanvasViewportMeasurement();
    }

    private void SyncDiagramCanvasViewportMeasurement()
    {
        double outerWidth = DiagramVisibleViewportBorder.ActualWidth > 0d
            ? DiagramVisibleViewportBorder.ActualWidth
            : DiagramVisibleViewportBorder.Width;
        double outerHeight = DiagramVisibleViewportBorder.ActualHeight > 0d
            ? DiagramVisibleViewportBorder.ActualHeight
            : DiagramVisibleViewportBorder.Height;
        double innerWidth = DiagramHostBorder.ActualWidth > 0d
            ? DiagramHostBorder.ActualWidth
            : (double.IsNaN(DiagramHostBorder.Width) ? outerWidth : DiagramHostBorder.Width);
        double innerHeight = DiagramHostBorder.ActualHeight > 0d
            ? DiagramHostBorder.ActualHeight
            : (double.IsNaN(DiagramHostBorder.Height) ? outerHeight : DiagramHostBorder.Height);

        double originX = Math.Max(0d, -DiagramHostViewportTranslate.X);
        double originY = Math.Max(0d, -DiagramHostViewportTranslate.Y);
        double right = Math.Min(innerWidth, outerWidth - DiagramHostViewportTranslate.X);
        double bottom = Math.Min(innerHeight, outerHeight - DiagramHostViewportTranslate.Y);
        double width = Math.Max(0d, right - originX);
        double height = Math.Max(0d, bottom - originY);

        SyncDiagramCanvasViewportMeasurement(width, height, originX, originY);
    }

    private void SyncDiagramCanvasViewportMeasurement(
        double width,
        double height,
        double originX = 0d,
        double originY = 0d)
    {
        if (width <= 0d
            || height <= 0d
            || double.IsNaN(width)
            || double.IsNaN(height)
            || double.IsNaN(originX)
            || double.IsNaN(originY)
            || double.IsInfinity(width)
            || double.IsInfinity(height)
            || double.IsInfinity(originX)
            || double.IsInfinity(originY))
        {
            return;
        }

        DiagramImageCaptureTarget.SetViewportMeasurementOverride(width, height, originX, originY);
    }

    private void ScheduleInitialDiagramFitAfterHostSettled()
    {
        if (_isInitialDiagramFitScheduled
            || _initialDiagramFitAttemptCount >= MaxInitialDiagramFitAttempts
            || DataContext is not ResultReviewViewModel { IsDiagramFullScreen: false, DiagramRenderer: { } })
        {
            return;
        }

        _isInitialDiagramFitScheduled = true;
        _initialDiagramFitAttemptCount++;

        Dispatcher.BeginInvoke(
            new Action(() =>
            {
                Dispatcher.BeginInvoke(
                    new Action(() =>
                    {
                        _isInitialDiagramFitScheduled = false;
                        if (DataContext is ResultReviewViewModel { IsDiagramFullScreen: false, DiagramRenderer: { } renderer }
                            && IsDiagramHostReady())
                        {
                            if (!TryRequestDiagramCanvasFit(DiagramImageCaptureTarget, "diagram-host-settled", forceResetToFit: false))
                            {
                                renderer.RequestViewportSettledFit("diagram-host-settled");
                            }
                        }
                    }),
                    DispatcherPriority.ContextIdle);
            }),
            DispatcherPriority.Render);
    }

    private bool IsDiagramHostReady()
    {
        Border? border = DiagramHostBorder;
        return border is not null
            && border.Visibility == Visibility.Visible
            && border.ActualWidth >= MinimumSettledDiagramHostDimension
            && border.ActualHeight >= MinimumSettledDiagramHostDimension;
    }

    private void ResetInitialDiagramFitState()
    {
        _isInitialDiagramFitScheduled = false;
        _initialDiagramFitAttemptCount = 0;
    }

    private void ResetDiagramViewportSizeLock()
    {
        _hasLockedDiagramViewportSize = false;
        _lockedDiagramHostWidth = 0d;
        _lockedDiagramHostHeight = 0d;
        _lockedDiagramAspectRatio = double.NaN;
    }

    private void OnSaveDiagramImageClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramImage(DiagramImageCaptureTarget.ContentCaptureTarget);
    }

    private void OnExportComboBoxSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (sender is not ComboBox { SelectedIndex: >= 0 } cb)
        {
            return;
        }

        // 항목 선택 즉시 초기화 → 다음에 열었을 때 빈 placeholder 상태로 복귀
        int selectedIndex = cb.SelectedIndex;
        cb.SelectedIndex = -1;

        switch (selectedIndex)
        {
            case 0: OnSaveDiagramImageClick(cb, new RoutedEventArgs()); break;
            case 1: OnSaveDiagramPdfClick(cb, new RoutedEventArgs()); break;
            case 2: OnSaveDiagramJsonClick(cb, new RoutedEventArgs()); break;
        }
    }

    private void OnSaveDiagramPdfClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramPdf(DiagramImageCaptureTarget.ContentCaptureTarget);
    }

    private async void OnSaveDiagramJsonClick(object sender, RoutedEventArgs e)
    {
        await SaveDiagramJsonAsync();
    }

    private void OnSaveFullScreenDiagramImageClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramImage(FullScreenDiagramCanvas.ContentCaptureTarget);
    }

    private void SaveDiagramImage(FrameworkElement? captureTarget)
    {
        if (DataContext is not ResultReviewViewModel viewModel)
        {
            return;
        }

        if (!viewModel.HasDiagramRenderer || !IsCaptureTargetReady(captureTarget))
        {
            viewModel.NotifyDrawingImageSaveUnavailable();
            return;
        }

        MessageBoxResult confirmation = MessageBox.Show(
            Window.GetWindow(this),
            "결과를 확인한 뒤 진행해 주세요.\n도면 이미지 저장은 서버 저장이 아니라 PNG 파일 다운로드입니다.",
            "결과 검토 확인",
            MessageBoxButton.OKCancel,
            MessageBoxImage.Information);

        if (confirmation != MessageBoxResult.OK)
        {
            viewModel.NotifyDrawingImageSaveCanceled();
            return;
        }

        SaveFileDialog dialog = new()
        {
            Title = "도면 이미지 저장",
            Filter = "PNG 이미지 (*.png)|*.png",
            DefaultExt = ".png",
            AddExtension = true,
            FileName = viewModel.GetDefaultDrawingImageFileName()
        };

        bool? result = dialog.ShowDialog(Window.GetWindow(this));
        if (result != true)
        {
            viewModel.NotifyDrawingImageSaveCanceled();
            return;
        }

        try
        {
            SaveFrameworkElementAsPng(captureTarget!, dialog.FileName);

            viewModel.NotifyDrawingImageSaveSucceeded(dialog.FileName);
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Diagram image save failed: {ex}");
            viewModel.NotifyDrawingImageSaveFailed();
        }
    }

    private void SaveDiagramPdf(FrameworkElement? captureTarget)
    {
        if (DataContext is not ResultReviewViewModel viewModel)
        {
            return;
        }

        if (!viewModel.HasDiagramRenderer || !IsCaptureTargetReady(captureTarget))
        {
            viewModel.NotifyDrawingImageSaveUnavailable();
            return;
        }

        SaveFileDialog dialog = new()
        {
            Title = "도면 PDF 저장",
            Filter = "PDF 파일 (*.pdf)|*.pdf",
            DefaultExt = ".pdf",
            AddExtension = true,
            FileName = viewModel.GetDefaultDrawingExportFileName(".pdf")
        };

        bool? result = dialog.ShowDialog(Window.GetWindow(this));
        if (result != true)
        {
            viewModel.NotifyDrawingImageSaveCanceled();
            return;
        }

        try
        {
            SaveFrameworkElementAsPdf(captureTarget!, dialog.FileName);
            viewModel.NotifyDrawingImageSaveSucceeded(dialog.FileName);
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Diagram PDF save failed: {ex}");
            viewModel.NotifyDrawingImageSaveFailed();
        }
    }

    private async Task SaveDiagramJsonAsync()
    {
        if (DataContext is not ResultReviewViewModel viewModel)
        {
            return;
        }

        if (!await viewModel.EnsureRawResultJsonLoadedAsync())
        {
            viewModel.NotifyDrawingImageSaveFailed();
            return;
        }

        SaveFileDialog dialog = new()
        {
            Title = "도면 JSON 저장",
            Filter = "JSON 파일 (*.json)|*.json",
            DefaultExt = ".json",
            AddExtension = true,
            FileName = viewModel.GetDefaultDrawingExportFileName(".json")
        };

        bool? result = dialog.ShowDialog(Window.GetWindow(this));
        if (result != true)
        {
            viewModel.NotifyDrawingImageSaveCanceled();
            return;
        }

        try
        {
            await File.WriteAllTextAsync(dialog.FileName, viewModel.RawResultJson, Encoding.UTF8);
            viewModel.NotifyDrawingImageSaveSucceeded(dialog.FileName);
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Diagram JSON save failed: {ex}");
            viewModel.NotifyDrawingImageSaveFailed();
        }
    }

    private void ScheduleFullScreenFitToScreen()
    {
        if (_isFullScreenFitScheduled)
        {
            return;
        }

        _isFullScreenFitScheduled = true;
        _fullScreenFitRetryCount = 0;
        Dispatcher.BeginInvoke(new Action(ApplyFullScreenFitToScreen), DispatcherPriority.Loaded);
    }

    private void ApplyFullScreenFitToScreen()
    {
        Dispatcher.BeginInvoke(
            new Action(() =>
            {
                _isFullScreenFitScheduled = false;

                if (DataContext is not ResultReviewViewModel { IsDiagramFullScreen: true } viewModel
                    || viewModel.DiagramRenderer is null)
                {
                    return;
                }

                UpdateFullScreenDiagramHostHeight();

                if (!TryGetFullScreenCaptureSize(out _, out _))
                {
                    RetryFullScreenFitIfNeeded();
                    return;
                }

                if (!TryRequestDiagramCanvasFit(
                        FullScreenDiagramImageCaptureTarget,
                        "fullscreen-settled",
                        forceResetToFit: true))
                {
                    viewModel.DiagramRenderer.ResetToFit();
                    RetryFullScreenFitIfNeeded();
                }

                Dispatcher.BeginInvoke(
                    new Action(() =>
                    {
                        if (DataContext is ResultReviewViewModel { IsDiagramFullScreen: true, DiagramRenderer: { } renderer }
                            && TryGetFullScreenCaptureSize(out _, out _))
                        {
                            if (!TryRequestDiagramCanvasFit(
                                    FullScreenDiagramImageCaptureTarget,
                                    "fullscreen-context-idle",
                                    forceResetToFit: true))
                            {
                                renderer.ResetToFit();
                            }
                        }
                    }),
                    DispatcherPriority.ContextIdle);
            }),
            DispatcherPriority.Render);
    }

    private bool TryGetFullScreenCaptureSize(out double width, out double height)
    {
        FullScreenDiagramImageCaptureTarget.UpdateLayout();
        width = FullScreenDiagramImageCaptureTarget.ActualWidth;
        height = FullScreenDiagramImageCaptureTarget.ActualHeight;
        // 렌더러 viewport 폭은 inner host width 사용 (UpdateFullScreenDiagramHostHeight 와 통일).
        double innerWidth = FullScreenDiagramHostBorder.ActualWidth > 0d
            ? FullScreenDiagramHostBorder.ActualWidth
            : (double.IsNaN(FullScreenDiagramHostBorder.Width) ? width : FullScreenDiagramHostBorder.Width);
        SyncFullScreenDiagramCanvasViewportMeasurement(innerWidth, height);
        return width > 0d && height > 0d;
    }

    private void UpdateFullScreenDiagramHostHeight()
    {
        if (DataContext is not ResultReviewViewModel { IsDiagramFullScreen: true })
        {
            return;
        }

        double width = FullScreenDiagramImageCaptureTarget.ActualWidth;
        double visibleHeight = FullScreenDiagramImageCaptureTarget.ActualHeight;

        if (width <= 0d
            || visibleHeight <= 0d
            || double.IsNaN(width)
            || double.IsNaN(visibleHeight)
            || double.IsInfinity(width)
            || double.IsInfinity(visibleHeight))
        {
            return;
        }

        double aspectRatio = (DataContext as ResultReviewViewModel)?.DiagramAspectRatio ?? (16d / 9d);
        if (aspectRatio <= 0d || double.IsNaN(aspectRatio) || double.IsInfinity(aspectRatio))
        {
            return;
        }

        double maxHeight = Math.Max(FullScreenDiagramHostMaxHeight, visibleHeight);
        double targetHostHeight = Math.Max(
            visibleHeight,
            Math.Clamp(width / aspectRatio, DiagramHostMinHeight, maxHeight));
        // X 도 Y 와 같은 분리 패턴 — visibleHeight * aspect 로 동적 계산, 최소 width 확보.
        // 4K+ 모니터에서 window 너비 자체가 클 때도 inner 가 그만큼 확장될 수 있도록
        // maxWidth 를 visible width 와 함께 max 처리. (Y 의 maxHeight 처리 동일.)
        double maxWidth = Math.Max(FullScreenDiagramHostMaxWidth, width);
        double targetHostWidth = Math.Max(
            width,
            Math.Clamp(visibleHeight * aspectRatio, DiagramHostMinWidth, maxWidth));

        SetHeightIfChanged(FullScreenDiagramHostBorder, targetHostHeight);
        SetWidthIfChanged(FullScreenDiagramHostBorder, targetHostWidth);
        UpdateFullScreenDiagramHostViewportOffset();
        // 렌더러도 inner host width 를 viewport 폭으로 인식 (Y 와 일관).
        SyncFullScreenDiagramCanvasViewportMeasurement(targetHostWidth, visibleHeight);
    }

    private void UpdateFullScreenDiagramHostViewportOffset()
    {
        // window 가 inner host 보다 넓을 때 가로 중앙 정렬 (Canvas 가 alignment 무시하므로 transform 사용).
        Border? host = FullScreenDiagramHostBorder;
        double outerWidth = FullScreenDiagramImageCaptureTarget?.ActualWidth ?? 0d;
        if (host is not null)
        {
            double innerWidth = double.IsNaN(host.Width) ? host.ActualWidth : host.Width;
            FullScreenDiagramHostViewportTranslate.X = (outerWidth > innerWidth && innerWidth > 0d)
                ? (outerWidth - innerWidth) / 2d
                : 0d;
        }
        else
        {
            FullScreenDiagramHostViewportTranslate.X = 0d;
        }
        FullScreenDiagramHostViewportTranslate.Y = 0d;
    }

    private void SyncFullScreenDiagramCanvasViewportMeasurement(double width, double height)
    {
        if (width <= 0d
            || height <= 0d
            || double.IsNaN(width)
            || double.IsNaN(height)
            || double.IsInfinity(width)
            || double.IsInfinity(height))
        {
            return;
        }

        FullScreenDiagramCanvas.SetViewportMeasurementOverride(width, height);
    }

    private static bool TryRequestDiagramCanvasFit(
        DependencyObject? root,
        string reason,
        bool forceResetToFit)
    {
        return root is not null
            && FindVisualChild<DiagramCanvasView>(root) is { } canvas
            && canvas.RequestViewportFit(reason, forceResetToFit);
    }

    private static T? FindVisualChild<T>(DependencyObject parent)
        where T : DependencyObject
    {
        if (parent is T typed)
        {
            return typed;
        }

        int childCount = VisualTreeHelper.GetChildrenCount(parent);
        for (int i = 0; i < childCount; i++)
        {
            DependencyObject child = VisualTreeHelper.GetChild(parent, i);
            if (FindVisualChild<T>(child) is { } found)
            {
                return found;
            }
        }

        return null;
    }

    private void RetryFullScreenFitIfNeeded()
    {
        const int maxRetryCount = 4;
        if (_fullScreenFitRetryCount >= maxRetryCount)
        {
            return;
        }

        _fullScreenFitRetryCount++;
        _isFullScreenFitScheduled = true;
        Dispatcher.BeginInvoke(new Action(ApplyFullScreenFitToScreen), DispatcherPriority.ContextIdle);
    }

    private static bool IsCaptureTargetReady(FrameworkElement? target)
    {
        if (target is null)
        {
            return false;
        }

        target.UpdateLayout();
        return target.Visibility == Visibility.Visible
            && target.ActualWidth > 0
            && target.ActualHeight > 0;
    }

    private static void SaveFrameworkElementAsPng(FrameworkElement target, string filePath)
    {
        RenderTargetBitmap bitmap = RenderFrameworkElement(target);

        PngBitmapEncoder encoder = new();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));

        using FileStream stream = new(filePath, FileMode.Create, FileAccess.Write);
        encoder.Save(stream);
    }

    private static void SaveFrameworkElementAsPdf(FrameworkElement target, string filePath)
    {
        RenderTargetBitmap bitmap = RenderFrameworkElement(target);
        int w = bitmap.PixelWidth;
        int h = bitmap.PixelHeight;

        // Pbgra32(B,G,R,A pre-multiplied) → RGB + 흰 배경 합성
        // FormatConvertedBitmap은 채널 순서가 잘못 변환되므로 직접 처리.
        // output_channel = premul_channel + (255 - alpha)  (white compositing)
        int stride4 = w * 4;
        byte[] bgra = new byte[stride4 * h];
        bitmap.CopyPixels(bgra, stride4, 0);

        int stride3 = w * 3;
        byte[] pixels = new byte[stride3 * h];
        for (int i = 0; i < w * h; i++)
        {
            int s = i * 4;
            int d = i * 3;
            byte blend = (byte)(255 - bgra[s + 3]); // 255 - alpha
            pixels[d]     = (byte)Math.Min(255, bgra[s + 2] + blend); // R
            pixels[d + 1] = (byte)Math.Min(255, bgra[s + 1] + blend); // G
            pixels[d + 2] = (byte)Math.Min(255, bgra[s]     + blend); // B
        }

        using MemoryStream compressedPixels = new();
        using (ZLibStream zlib = new(compressedPixels, CompressionLevel.Optimal, leaveOpen: true))
        {
            zlib.Write(pixels, 0, pixels.Length);
        }

        byte[] imageData = compressedPixels.ToArray();
        double pageWidth = w * 72d / 96d;
        double pageHeight = h * 72d / 96d;
        string width = FormatPdfNumber(pageWidth);
        string height = FormatPdfNumber(pageHeight);
        string content = $"q\n{width} 0 0 {height} 0 0 cm\n/Im0 Do\nQ\n";

        using FileStream stream = new(filePath, FileMode.Create, FileAccess.Write);
        WriteAscii(stream, "%PDF-1.4\n");

        long[] offsets = new long[6];
        WritePdfObject(stream, offsets, 1, "<< /Type /Catalog /Pages 2 0 R >>");
        WritePdfObject(stream, offsets, 2, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
        WritePdfObject(
            stream,
            offsets,
            3,
            $"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>");
        WritePdfObject(
            stream,
            offsets,
            4,
            $"<< /Length {Encoding.ASCII.GetByteCount(content).ToString(CultureInfo.InvariantCulture)} >>\nstream\n{content}endstream");

        offsets[5] = stream.Position;
        WriteAscii(
            stream,
            $"5 0 obj\n<< /Type /XObject /Subtype /Image /Width {w.ToString(CultureInfo.InvariantCulture)} /Height {h.ToString(CultureInfo.InvariantCulture)} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {imageData.Length.ToString(CultureInfo.InvariantCulture)} >>\nstream\n");
        stream.Write(imageData, 0, imageData.Length);
        WriteAscii(stream, "\nendstream\nendobj\n");

        long xrefOffset = stream.Position;
        WriteAscii(stream, "xref\n0 6\n0000000000 65535 f \n");
        for (int i = 1; i < offsets.Length; i++)
        {
            WriteAscii(stream, offsets[i].ToString("0000000000", CultureInfo.InvariantCulture) + " 00000 n \n");
        }

        WriteAscii(stream, $"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xrefOffset.ToString(CultureInfo.InvariantCulture)}\n%%EOF");
    }

    private static RenderTargetBitmap RenderFrameworkElement(FrameworkElement target)
    {
        target.UpdateLayout();

        int pixelWidth = (int)Math.Ceiling(target.ActualWidth);
        int pixelHeight = (int)Math.Ceiling(target.ActualHeight);
        if (pixelWidth <= 0 || pixelHeight <= 0)
        {
            throw new InvalidOperationException("도면 렌더링 영역을 확인할 수 없습니다.");
        }

        RenderTargetBitmap bitmap = new(
            pixelWidth,
            pixelHeight,
            96,
            96,
            PixelFormats.Pbgra32);
        bitmap.Render(target);
        return bitmap;
    }

    private static void WritePdfObject(Stream stream, long[] offsets, int objectNumber, string body)
    {
        offsets[objectNumber] = stream.Position;
        WriteAscii(stream, $"{objectNumber.ToString(CultureInfo.InvariantCulture)} 0 obj\n{body}\nendobj\n");
    }

    private static void WriteAscii(Stream stream, string value)
    {
        byte[] bytes = Encoding.ASCII.GetBytes(value);
        stream.Write(bytes, 0, bytes.Length);
    }

    private static string FormatPdfNumber(double value)
    {
        return value.ToString("0.###", CultureInfo.InvariantCulture);
    }
}
