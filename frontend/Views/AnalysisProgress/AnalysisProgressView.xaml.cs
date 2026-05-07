using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using frontend.ViewModels.Workflow;

namespace frontend.Views.AnalysisProgress;

public partial class AnalysisProgressView : UserControl
{
    public AnalysisProgressView()
    {
        InitializeComponent();
    }

    private async void UserControl_Loaded(object sender, RoutedEventArgs e)
    {
        if (DataContext is not AnalysisProgressViewModel viewModel)
        {
            return;
        }

        await Dispatcher.Yield(DispatcherPriority.Background);
        await viewModel.EnsureAnalysisStartedAsync();
    }
}
