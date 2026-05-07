using Microsoft.Win32;

namespace frontend.Services.Dialog;

public class FileDialogService : IFileDialogService
{
    public string? OpenFile(string filter = "Drawing files (*.pdf;*.dwg;*.dxf)|*.pdf;*.dwg;*.dxf|All files (*.*)|*.*")
    {
        OpenFileDialog dialog = new()
        {
            Title = "Select a drawing file",
            Filter = filter,
            Multiselect = false,
            CheckFileExists = true
        };

        return dialog.ShowDialog() == true ? dialog.FileName : null;
    }
}
