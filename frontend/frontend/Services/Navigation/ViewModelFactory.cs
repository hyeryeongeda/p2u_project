using System;
using System.Collections.Generic;
using frontend.Core;

namespace frontend.Services.Navigation;

public class ViewModelFactory : IViewModelFactory
{
    private readonly Dictionary<Type, Func<ViewModelBase>> _registrations = [];

    public void Register<TViewModel>(Func<TViewModel> factory)
        where TViewModel : ViewModelBase
    {
        ArgumentNullException.ThrowIfNull(factory);
        _registrations[typeof(TViewModel)] = () => factory();
    }

    public TViewModel Create<TViewModel>() where TViewModel : ViewModelBase
    {
        if (_registrations.TryGetValue(typeof(TViewModel), out Func<ViewModelBase>? factory))
        {
            return (TViewModel)factory();
        }

        throw new InvalidOperationException($"{typeof(TViewModel).Name}에 대한 ViewModel 팩토리 등록이 없습니다.");
    }
}
