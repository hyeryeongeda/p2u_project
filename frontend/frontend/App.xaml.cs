using System.Windows;
using frontend.Services.Analysis;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.State;
using frontend.ViewModels.Shell;
using frontend.ViewModels.Workflow;

namespace frontend;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        AppSession appSession = new();
        ViewModelFactory viewModelFactory = new();
        IFileDialogService fileDialogService = new FileDialogService();
        IAnalysisService analysisService = new MockAnalysisService();
        IResultStorageService resultStorageService = new MockResultStorageService();
        INavigationService navigationService = new NavigationService(viewModelFactory);

        viewModelFactory.Register(() => new HomeViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new UploadViewModel(appSession, navigationService, fileDialogService));
        viewModelFactory.Register(() => new AnalysisProgressViewModel(appSession, navigationService, analysisService));
        viewModelFactory.Register(() => new ResultReviewViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new SaveResultViewModel(appSession, navigationService, resultStorageService));

        MainViewModel mainViewModel = new(navigationService, appSession);

        MainWindow mainWindow = new()
        {
            DataContext = mainViewModel
        };

        MainWindow = mainWindow;
        mainWindow.Show();
    }
}
