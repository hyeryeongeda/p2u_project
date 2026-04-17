namespace frontend.Models;

public class ProjectSession
{
    public DrawingFile? SelectedDrawingFile { get; set; }

    public string StatusMessage { get; set; } = "프로젝트가 아직 시작되지 않았습니다.";
}
