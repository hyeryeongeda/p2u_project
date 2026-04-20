using System.ComponentModel;
using frontend.Core;

namespace frontend.Services.Navigation;

public interface INavigationService : INotifyPropertyChanged
{
    ViewModelBase? CurrentViewModel { get; }

    bool CanGoBack { get; }

    void NavigateTo<TViewModel>(bool clearHistory = false) where TViewModel : ViewModelBase;

    void GoBack();
}
