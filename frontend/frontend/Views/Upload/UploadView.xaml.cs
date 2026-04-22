using System.Linq;
using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Workflow;

namespace frontend.Views.Upload;

public partial class UploadView : UserControl
{
    public UploadView()
    {
        InitializeComponent();
    }

    private void DropZone_PreviewDragOver(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop))
        {
            string[]? files = e.Data.GetData(DataFormats.FileDrop) as string[];
            e.Effects = files is { Length: > 0 } ? DragDropEffects.Copy : DragDropEffects.None;
        }
        else
        {
            e.Effects = DragDropEffects.None;
        }

        e.Handled = true;
    }

    private void DropZone_Drop(object sender, DragEventArgs e)
    {
        if (DataContext is not UploadViewModel viewModel || !e.Data.GetDataPresent(DataFormats.FileDrop))
        {
            return;
        }

        string[]? files = e.Data.GetData(DataFormats.FileDrop) as string[];
        string? firstFile = files?.FirstOrDefault();

        if (!string.IsNullOrWhiteSpace(firstFile))
        {
            viewModel.HandleDroppedFile(firstFile);
        }

        e.Handled = true;
    }
}
