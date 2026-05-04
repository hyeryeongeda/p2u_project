using System;
using System.Collections.Generic;
using frontend.Core;
using frontend.State;

namespace frontend.Services.Navigation;

public class NavigationService : ObservableObject, INavigationService
{
    private readonly IViewModelFactory _viewModelFactory;
    private readonly AppSession _session;
    private readonly Stack<ViewModelBase> _history = [];
    private readonly HashSet<Type> _unauthenticatedAllowedTypes = [];
    private ViewModelBase? _currentViewModel;

    public NavigationService(IViewModelFactory viewModelFactory, AppSession session)
    {
        _viewModelFactory = viewModelFactory ?? throw new ArgumentNullException(nameof(viewModelFactory));
        _session = session ?? throw new ArgumentNullException(nameof(session));
    }

    public ViewModelBase? CurrentViewModel
    {
        get => _currentViewModel;
        private set => SetProperty(ref _currentViewModel, value);
    }

    public bool CanGoBack => _history.Count > 0;

    public void AllowUnauthenticated<TViewModel>() where TViewModel : ViewModelBase
    {
        _unauthenticatedAllowedTypes.Add(typeof(TViewModel));
    }

    public void NavigateTo<TViewModel>(bool clearHistory = false) where TViewModel : ViewModelBase
    {
        Type requestedType = typeof(TViewModel);

        // ===== 비인가 접근 가드 (S306-285) =====
        // 보호 화면으로 진입하려 하는데 세션이 미인증 상태면 Login 으로 강제 우회.
        // 공개 화이트리스트(Login/SignUp 등) 는 그대로 통과.
        if (!_unauthenticatedAllowedTypes.Contains(requestedType) && !_session.IsAuthenticated)
        {
            Type? loginType = ResolveLoginTypeOrNull();

            if (loginType is null || requestedType == loginType)
            {
                // Login 화이트리스트 설정이 누락되었거나, 이미 Login 으로 가는 중 → 무한 루프 방지.
                return;
            }

            NavigateInternal(loginType, clearHistory: true);
            return;
        }

        NavigateInternal(requestedType, clearHistory);
    }

    public void GoBack()
    {
        if (!CanGoBack)
        {
            return;
        }

        ViewModelBase? discardedViewModel = CurrentViewModel;
        discardedViewModel?.OnNavigatedFrom();
        CurrentViewModel = _history.Pop();
        DisposeViewModel(discardedViewModel);
        CurrentViewModel.OnNavigatedTo();
        OnPropertyChanged(nameof(CanGoBack));
    }

    /// <summary>
    /// 화이트리스트에 등록된 VM 중 "Login" 역할인 타입을 찾는다.
    /// 관례상 타입 이름이 "LoginViewModel" 인 것을 사용한다.
    /// </summary>
    private Type? ResolveLoginTypeOrNull()
    {
        foreach (Type type in _unauthenticatedAllowedTypes)
        {
            if (type.Name == "LoginViewModel")
            {
                return type;
            }
        }

        return null;
    }

    private void NavigateInternal(Type viewModelType, bool clearHistory)
    {
        ViewModelBase? previousViewModel = CurrentViewModel;
        previousViewModel?.OnNavigatedFrom();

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

        CurrentViewModel = _viewModelFactory.Create(viewModelType);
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
