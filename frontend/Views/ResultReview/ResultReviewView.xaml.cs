using System;
using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using frontend.Views.Diagram;
using frontend.ViewModels.Workflow;
using Microsoft.Win32;

namespace frontend.Views.ResultReview;

public partial class ResultReviewView : UserControl
{
    public ResultReviewView()
    {
        InitializeComponent();
    }

    private void OnSaveDiagramImageClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not ResultReviewViewModel viewModel)
        {
            return;
        }

        if (!viewModel.HasDiagramRenderer || !IsCaptureTargetReady(DiagramImageCaptureTarget))
        {
            viewModel.NotifyDrawingImageSaveUnavailable();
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
            DiagramCanvasView? diagramView = FindDescendant<DiagramCanvasView>(DiagramImageCaptureTarget);
            diagramView?.SetCaptureChromeVisible(false);
            try
            {
                SaveFrameworkElementAsPng(DiagramImageCaptureTarget, dialog.FileName);
            }
            finally
            {
                diagramView?.SetCaptureChromeVisible(true);
            }

            viewModel.NotifyDrawingImageSaveSucceeded(dialog.FileName);
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Diagram image save failed: {ex}");
            viewModel.NotifyDrawingImageSaveFailed();
        }
    }

    private static bool IsCaptureTargetReady(FrameworkElement target)
    {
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

    private static T? FindDescendant<T>(DependencyObject root)
        where T : DependencyObject
    {
        int childCount = VisualTreeHelper.GetChildrenCount(root);
        for (int index = 0; index < childCount; index++)
        {
            DependencyObject child = VisualTreeHelper.GetChild(root, index);
            if (child is T typedChild)
            {
                return typedChild;
            }

            T? descendant = FindDescendant<T>(child);
            if (descendant is not null)
            {
                return descendant;
            }
        }

        return null;
    }
}
