using System;
using frontend.Core;

namespace frontend.Services.Navigation;

public interface IViewModelFactory
{
    TViewModel Create<TViewModel>() where TViewModel : ViewModelBase;

    /// <summary>
    /// 런타임 Type 으로 등록된 ViewModel 을 생성. NavigationService 가 런타임 분기(예: Login 리다이렉트)에 사용한다.
    /// </summary>
    ViewModelBase Create(Type viewModelType);
}
