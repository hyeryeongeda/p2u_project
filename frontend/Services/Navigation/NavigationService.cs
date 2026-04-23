using System;
using System.Collections.Generic;
using frontend.Core;

namespace frontend.Services.Navigation;

public class NavigationService : ObservableObject, INavigationService
{
    private readonly IViewModelFactory _viewModelFactory;
    private readonly Stack<ViewModelBase> _history = [];
    private ViewModelBase? _currentViewModel;

    public NavigationService(IViewModelFactory viewModelFactory)
    {
        _viewModelFactory = viewModelFactory ?? throw new ArgumentNullException(nameof(viewModelFactory));
    }

    public ViewModelBase? CurrentViewModel
    {
        get => _currentViewModel;
        private set => SetProperty(ref _currentViewModel, value);
    }

    public bool CanGoBack => _history.Count > 0;

    public void NavigateTo<TViewModel>(bool clearHistory = false) where TViewModel : ViewModelBase
    {
        ViewModelBase? previousViewModel = CurrentViewModel;

        if (previousViewModel is not null && !clearHistory)
        {
            _history.Push(previousViewModel);
            previousViewModel = null;
        }

        if (clearHistory)
        {
            DisposeHistory();
            DisposeViewModel(previousViewModel);
        }

        CurrentViewModel = _viewModelFactory.Create<TViewModel>();
        CurrentViewModel.OnNavigatedTo();
        OnPropertyChanged(nameof(CanGoBack));
    }

    public void GoBack()
    {
        if (!CanGoBack)
        {
            return;
        }

        ViewModelBase? discardedViewModel = CurrentViewModel;
        CurrentViewModel = _history.Pop();
        DisposeViewModel(discardedViewModel);
        CurrentViewModel.OnNavigatedTo();
        OnPropertyChanged(nameof(CanGoBack));
    }

    private void DisposeHistory()
    {
        while (_history.Count > 0)
        {
            DisposeViewModel(_history.Pop());
        }
    }

    private static void DisposeViewModel(ViewModelBase? viewModel)
    {
        viewModel?.Dispose();
    }
}
