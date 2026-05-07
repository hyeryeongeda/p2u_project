using System;
using System.ComponentModel;
using frontend.State;

namespace frontend.Core;

public abstract class ViewModelBase : ObservableObject, IDisposable
{
    private bool _isDisposed;

    protected ViewModelBase(AppSession session)
    {
        Session = session ?? throw new ArgumentNullException(nameof(session));
        Session.PropertyChanged += HandleSessionPropertyChanged;
    }

    protected AppSession Session { get; }

    public virtual void OnNavigatedTo()
    {
    }

    public virtual void OnNavigatedFrom()
    {
    }

    public void Dispose()
    {
        if (_isDisposed)
        {
            return;
        }

        DisposeCore();
        Session.PropertyChanged -= HandleSessionPropertyChanged;
        _isDisposed = true;
        GC.SuppressFinalize(this);
    }

    protected virtual void DisposeCore()
    {
    }

    protected virtual void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
    }

    private void HandleSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        OnSessionPropertyChanged(sender, e);
    }
}
