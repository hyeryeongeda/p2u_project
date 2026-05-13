using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using frontend.ViewModels.Workflow;
using Microsoft.Win32;

namespace frontend.Views.ResultReview;

public partial class ResultReviewView : UserControl
{
    private const double DiagramHostMinHeight = 420d;
    private const double DiagramHostMaxHeight = 1400d;
    private const double DiagramHostHeightChangeEpsilon = 0.5d;

    private INotifyPropertyChanged? _observedViewModel;
    private Window? _hostWindow;
    private bool _isFullScreenFitScheduled;
    private int _fullScreenFitRetryCount;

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
        if (e.PropertyName is nameof(ResultReviewViewModel.DiagramRenderer)
            or nameof(ResultReviewViewModel.DiagramAspectRatio)
            or nameof(ResultReviewViewModel.HasDiagramRenderer))
        {
            ScheduleDiagramHostHeightUpdate();
        }

        if (e.PropertyName == nameof(ResultReviewViewModel.IsDiagramFullScreen)
            && DataContext is ResultReviewViewModel { IsDiagramFullScreen: true })
        {
            ScheduleFullScreenFitToScreen();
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
        }
    }

    private void DetachWindowPreviewKeyDown()
    {
        if (_hostWindow is not null)
        {
            _hostWindow.PreviewKeyDown -= OnHostWindowPreviewKeyDown;
            _hostWindow = null;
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
        // 너비 변경에만 반응. 높이 변경은 본 핸들러가 유발한 것이거나 이미 적용된 결과이므로 무시.
        if (!e.WidthChanged)
        {
            return;
        }

        UpdateDiagramHostHeight();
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

    private void ScheduleDiagramHostHeightUpdate()
    {
        // 레이아웃이 한 번 안정된 뒤 적용해 ActualWidth가 결정되도록 한다.
        Dispatcher.BeginInvoke(new Action(UpdateDiagramHostHeight), DispatcherPriority.Loaded);
    }

    private void UpdateDiagramHostHeight()
    {
        Border? border = DiagramHostBorder;
        if (border is null)
        {
            return;
        }

        double width = border.ActualWidth;
        if (width <= 0d)
        {
            return;
        }

        double aspectRatio = (DataContext as ResultReviewViewModel)?.DiagramAspectRatio ?? (16d / 9d);
        if (aspectRatio <= 0d || double.IsNaN(aspectRatio) || double.IsInfinity(aspectRatio))
        {
            return;
        }

        double targetHeight = width / aspectRatio;
        targetHeight = Math.Clamp(targetHeight, DiagramHostMinHeight, DiagramHostMaxHeight);

        double currentHeight = double.IsNaN(border.Height) ? border.ActualHeight : border.Height;
        if (Math.Abs(currentHeight - targetHeight) <= DiagramHostHeightChangeEpsilon)
        {
            return;
        }

        border.Height = targetHeight;
    }

    private void OnSaveDiagramImageClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramImage(DiagramImageCaptureTarget);
    }

    private void OnSaveFullScreenDiagramImageClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramImage(FullScreenDiagramImageCaptureTarget);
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

                if (!TryGetFullScreenCaptureSize(out _, out _))
                {
                    RetryFullScreenFitIfNeeded();
                    return;
                }

                viewModel.DiagramRenderer.ResetToFit();
                Dispatcher.BeginInvoke(
                    new Action(() =>
                    {
                        if (DataContext is ResultReviewViewModel { IsDiagramFullScreen: true, DiagramRenderer: { } renderer }
                            && TryGetFullScreenCaptureSize(out _, out _))
                        {
                            renderer.ResetToFit();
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
        return width > 0d && height > 0d;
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

        PngBitmapEncoder encoder = new();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));

        using FileStream stream = new(filePath, FileMode.Create, FileAccess.Write);
        encoder.Save(stream);
    }
}
