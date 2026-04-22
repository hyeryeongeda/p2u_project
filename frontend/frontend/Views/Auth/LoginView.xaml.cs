using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Auth;

namespace frontend.Views.Auth;

public partial class LoginView : UserControl
{
    public LoginView()
    {
        InitializeComponent();
    }

    /// <summary>
    /// PasswordBox.Password 는 보안상 데이터바인딩이 막혀 있어 코드비하인드로 VM 에 동기화합니다.
    /// </summary>
    private void PasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (DataContext is not LoginViewModel viewModel || sender is not PasswordBox passwordBox)
        {
            return;
        }

        viewModel.Password = passwordBox.Password;
    }
}
