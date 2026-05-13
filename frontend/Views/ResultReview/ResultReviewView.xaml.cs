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
using frontend.ViewModels.Diagram;
using frontend.ViewModels.Workflow;
using Microsoft.Win32;

namespace frontend.Views.ResultReview;

public partial class ResultReviewView : UserControl
{
    private const double DiagramHostMinHeight = 320d;
    private const double DiagramHostMaxHeight = 1400d;
    private const double DiagramHostHeightChangeEpsilon = 0.5d;
    private const double DiagramHostVisibleBottomMargin = 28d;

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
        double visibleHeight = ResolveVisibleDiagramHostHeight(border);
        if (visibleHeight > 0d)
        {
            double minHeight = Math.Min(DiagramHostMinHeight, visibleHeight);
            double maxHeight = Math.Min(DiagramHostMaxHeight, Math.Max(minHeight, visibleHeight));
            targetHeight = Math.Clamp(targetHeight, minHeight, maxHeight);
        }
        else
        {
            targetHeight = Math.Clamp(targetHeight, DiagramHostMinHeight, DiagramHostMaxHeight);
        }

        double currentHeight = double.IsNaN(border.Height) ? border.ActualHeight : border.Height;
        if (Math.Abs(currentHeight - targetHeight) <= DiagramHostHeightChangeEpsilon)
        {
            return;
        }

        border.Height = targetHeight;
    }

    private double ResolveVisibleDiagramHostHeight(FrameworkElement host)
    {
        if (ActualHeight <= 0d)
        {
            return double.NaN;
        }

        try
        {
            Point topLeft = host.TransformToAncestor(this).Transform(new Point(0d, 0d));
            return Math.Max(1d, ActualHeight - topLeft.Y - DiagramHostVisibleBottomMargin);
        }
        catch (InvalidOperationException)
        {
            return double.NaN;
        }
    }

    private void OnSaveDiagramImageClick(object sender, RoutedEventArgs e)
    {
        SaveDiagramImage(DiagramImageCaptureTarget);
    }

    private void OnExportMenuButtonClick(object sender, RoutedEventArgs e)
    {
        if (sender is Button { ContextMenu: { } menu } button)
        {
            menu.PlacementTarget = button;
            menu.IsOpen = true;
        }
    }

    private async void OnSaveDiagramPdfClick(object sender, RoutedEventArgs e)
    {
        await SaveDiagramPdfAsync(DiagramImageCaptureTarget);
    }

    private async void OnSaveDiagramJsonClick(object sender, RoutedEventArgs e)
    {
        await SaveDiagramJsonAsync();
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

    private async Task SaveDiagramPdfAsync(FrameworkElement? captureTarget)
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
            DiagramRendererViewModel renderer = viewModel.DiagramRenderer!;
            DiagramBackgroundMode originalMode = renderer.BackgroundMode;
            renderer.SetBackgroundMode(DiagramBackgroundMode.Light);

            // 바인딩 업데이트 → 레이아웃 → 렌더 순으로 dispatcher가 처리하도록 대기
            await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Render);
            captureTarget!.UpdateLayout();

            try
            {
                SaveFrameworkElementAsPdf(captureTarget!, dialog.FileName);
            }
            finally
            {
                renderer.SetBackgroundMode(originalMode);
            }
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
        RenderTargetBitmap bitmap = RenderFrameworkElement(target);

        PngBitmapEncoder encoder = new();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));

        using FileStream stream = new(filePath, FileMode.Create, FileAccess.Write);
        encoder.Save(stream);
    }

    private static void SaveFrameworkElementAsPdf(FrameworkElement target, string filePath)
    {
        RenderTargetBitmap bitmap = RenderFrameworkElement(target);

        // Pbgra32의 투명 픽셀(alpha=0)은 RGB가 모두 0이라 Rgb24로 변환하면 검정이 됨.
        // 흰 배경에 합성한 뒤 변환해야 투명 영역이 흰색으로 나온다.
        DrawingVisual visual = new();
        using (DrawingContext dc = visual.RenderOpen())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, bitmap.PixelWidth, bitmap.PixelHeight));
            dc.DrawImage(bitmap, new Rect(0, 0, bitmap.PixelWidth, bitmap.PixelHeight));
        }
        RenderTargetBitmap flatBitmap = new(bitmap.PixelWidth, bitmap.PixelHeight, 96, 96, PixelFormats.Pbgra32);
        flatBitmap.Render(visual);

        FormatConvertedBitmap rgbBitmap = new(flatBitmap, PixelFormats.Rgb24, null, 0);
        int stride = (rgbBitmap.PixelWidth * rgbBitmap.Format.BitsPerPixel + 7) / 8;
        byte[] pixels = new byte[stride * rgbBitmap.PixelHeight];
        rgbBitmap.CopyPixels(pixels, stride, 0);

        using MemoryStream compressedPixels = new();
        using (DeflateStream deflateStream = new(compressedPixels, CompressionLevel.Optimal, leaveOpen: true))
        {
            deflateStream.Write(pixels, 0, pixels.Length);
        }

        byte[] imageData = compressedPixels.ToArray();
        double pageWidth = rgbBitmap.PixelWidth * 72d / 96d;
        double pageHeight = rgbBitmap.PixelHeight * 72d / 96d;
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
            $"5 0 obj\n<< /Type /XObject /Subtype /Image /Width {rgbBitmap.PixelWidth.ToString(CultureInfo.InvariantCulture)} /Height {rgbBitmap.PixelHeight.ToString(CultureInfo.InvariantCulture)} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {imageData.Length.ToString(CultureInfo.InvariantCulture)} >>\nstream\n");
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
