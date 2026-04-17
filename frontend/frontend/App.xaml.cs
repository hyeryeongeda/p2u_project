using System.Windows;
using frontend.Models;
using frontend.Services;
using frontend.Services.Interfaces;
using frontend.ViewModels;
using frontend.ViewModels.Home;
using frontend.ViewModels.Upload;

namespace frontend;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        ProjectSession projectSession = new();
        IFileDialogService fileDialogService = new FileDialogService();
        INavigationService navigationService = new NavigationService();

        UploadViewModel uploadViewModel = new(fileDialogService, projectSession);
        HomeViewModel homeViewModel = new(navigationService, uploadViewModel);
        MainViewModel mainViewModel = new(navigationService, homeViewModel, uploadViewModel);

        MainWindow mainWindow = new()
        {
            DataContext = mainViewModel
        };

        MainWindow = mainWindow;
        mainWindow.Show();
    }
}
