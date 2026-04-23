using frontend.Core;

namespace frontend.Services.Navigation;

public interface IViewModelFactory
{
    TViewModel Create<TViewModel>() where TViewModel : ViewModelBase;
}
