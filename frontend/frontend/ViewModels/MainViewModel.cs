using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Interfaces;
using frontend.ViewModels.Home;
using frontend.ViewModels.Upload;

namespace frontend.ViewModels;

public class MainViewModel : ObservableObject
{
    private readonly INavigationService _navigationService;
    private readonly HomeViewModel _homeViewModel;
    private readonly UploadViewModel _uploadViewModel;

    public MainViewModel(
        INavigationService navigationService,
        HomeViewModel homeViewModel,
        UploadViewModel uploadViewModel)
    {
        _navigationService = navigationService;
        _homeViewModel = homeViewModel;
        _uploadViewModel = uploadViewModel;

        _navigationService.PropertyChanged += OnNavigationServicePropertyChanged;

        NavigateHomeCommand = new RelayCommand(() => _navigationService.NavigateTo(_homeViewModel));
        NavigateUploadCommand = new RelayCommand(() => _navigationService.NavigateTo(_uploadViewModel));

        _navigationService.NavigateTo(_homeViewModel);
    }

    public object? CurrentViewModel => _navigationService.CurrentViewModel;

    public ICommand NavigateHomeCommand { get; }

    public ICommand NavigateUploadCommand { get; }

    private void OnNavigationServicePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(INavigationService.CurrentViewModel))
        {
            OnPropertyChanged(nameof(CurrentViewModel));
        }
    }
}
