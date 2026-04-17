using System.ComponentModel;

namespace frontend.Services.Interfaces;

public interface INavigationService : INotifyPropertyChanged
{
    object? CurrentViewModel { get; }

    void NavigateTo(object viewModel);
}
