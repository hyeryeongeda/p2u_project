namespace frontend.Services.Interfaces;

public interface IFileDialogService
{
    string? OpenFile(string filter = "Drawing files (*.pdf;*.dwg;*.dxf)|*.pdf;*.dwg;*.dxf|All files (*.*)|*.*");
}
