using System.Windows.Controls;

namespace frontend.Views.AnalysisProgress;

public partial class AnalysisProgressView : UserControl
{
    public AnalysisProgressView()
    {
        InitializeComponent();
    }

    // 분석 시작 트리거는 더 이상 본 View 의 Loaded 이벤트에서 호출하지 않는다.
    // 분석은 UploadViewModel.StartAnalysis 가 IAnalysisRunner 에 위임해 백그라운드로 실행되며,
    // 본 View 는 단순한 진행 관전자(viewer) 역할만 한다.
}
