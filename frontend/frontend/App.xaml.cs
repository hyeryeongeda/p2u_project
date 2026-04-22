using System;
using System.Windows;
using frontend.Services.Api;
using frontend.Services.Analysis;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.State;
using frontend.ViewModels.Auth;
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
        IAnalysisService analysisService = CreateAnalysisService();
        IResultStorageService resultStorageService = new MockResultStorageService();
        INavigationService navigationService = new NavigationService(viewModelFactory);

        viewModelFactory.Register(() => new HomeViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new UploadViewModel(appSession, navigationService, fileDialogService));
        viewModelFactory.Register(() => new AnalysisProgressViewModel(appSession, navigationService, analysisService));
        viewModelFactory.Register(() => new ResultReviewViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new SaveResultViewModel(appSession, navigationService, resultStorageService));
        viewModelFactory.Register(() => new SignUpViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new LoginViewModel(appSession, navigationService));

        MainViewModel mainViewModel = new(navigationService, appSession);

        MainWindow mainWindow = new()
        {
            DataContext = mainViewModel
        };

        MainWindow = mainWindow;
        mainWindow.Show();
    }

    private static IAnalysisService CreateAnalysisService()
    {
        if (!IsEnabled(Environment.GetEnvironmentVariable("PID_USE_REAL_API")))
        {
            return new MockAnalysisService();
        }

        string apiBaseUrl = Environment.GetEnvironmentVariable("PID_API_BASE_URL")
            ?? "http://localhost:8000";

        // Minimal auth bootstrap until a login screen is added.
        // Set PID_API_ACCESS_TOKEN to send Authorization: Bearer {token}.
        AuthTokenProvider authTokenProvider = new(Environment.GetEnvironmentVariable("PID_API_ACCESS_TOKEN"));
        ApiClient apiClient = new(apiBaseUrl, authTokenProvider);

        return new AnalysisApiService(apiClient);
    }

    private static bool IsEnabled(string? value)
    {
        return string.Equals(value, "true", StringComparison.OrdinalIgnoreCase)
            || string.Equals(value, "1", StringComparison.OrdinalIgnoreCase)
            || string.Equals(value, "yes", StringComparison.OrdinalIgnoreCase);
    }
}
