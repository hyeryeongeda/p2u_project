using System;
using frontend.Core;
using frontend.Services.Interfaces;

namespace frontend.Services;

public class NavigationService : ObservableObject, INavigationService
{
    private object? _currentViewModel;

    public object? CurrentViewModel
    {
        get => _currentViewModel;
        private set => SetProperty(ref _currentViewModel, value);
    }

    public void NavigateTo(object viewModel)
    {
        CurrentViewModel = viewModel ?? throw new ArgumentNullException(nameof(viewModel));
    }
}
