using System.IO;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Interfaces;

namespace frontend.ViewModels.Upload;

public class UploadViewModel : ObservableObject
{
    private readonly IFileDialogService _fileDialogService;
    private readonly ProjectSession _projectSession;
    private string _selectedFilePath = "선택된 파일이 없습니다.";
    private string _statusMessage = "파일을 선택해주세요. 분석/저장 기능은 아직 준비 중입니다.";

    public UploadViewModel(IFileDialogService fileDialogService, ProjectSession projectSession)
    {
        _fileDialogService = fileDialogService;
        _projectSession = projectSession;
        SelectFileCommand = new RelayCommand(SelectFile);
    }

    public string SelectedFilePath
    {
        get => _selectedFilePath;
        private set => SetProperty(ref _selectedFilePath, value);
    }

    public string StatusMessage
    {
        get => _statusMessage;
        private set => SetProperty(ref _statusMessage, value);
    }

    public ICommand SelectFileCommand { get; }

    private void SelectFile()
    {
        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            StatusMessage = "파일 선택이 취소되었습니다.";
            return;
        }

        DrawingFile drawingFile = new()
        {
            FileName = Path.GetFileName(filePath),
            FilePath = filePath
        };

        _projectSession.SelectedDrawingFile = drawingFile;
        _projectSession.StatusMessage = $"{drawingFile.FileName} 파일이 선택되었습니다.";

        SelectedFilePath = drawingFile.FilePath;
        StatusMessage = "파일이 선택되었습니다. 분석/저장 기능은 아직 연결되지 않았습니다.";
    }
}
