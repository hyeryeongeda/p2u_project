# [TIL] WPF 바인딩과 화면 생명주기에서 놓치기 쉬운 것들

## 1. 배경

WPF MVVM 구조에서 분석 진행 화면을 구현하면서 다음 두 가지 문제가 발생했다.

- `ProgressBar.Value` 바인딩 오류
- 분석 진행 화면 이탈 후에도 polling callback이 계속 도착하는 문제

처음에는 단순 UI 오류처럼 보였지만, 실제로는 WPF 바인딩 기본 동작과 ViewModel 생명주기 관리가 함께 얽힌 문제였다.

---

## 2. 문제 1: ProgressBar가 읽기 전용 속성에 값을 쓰려고 함

### 에러 상황

앱 실행 직후 다음 예외가 발생했다.

```text
TwoWay 또는 OneWayToSource 바인딩은 읽기 전용 속성 'AnalysisProgress'에서 작동하지 않습니다.
```

ViewModel의 속성은 getter만 있는 읽기 전용 속성이었다.

```csharp
public int AnalysisProgress => Session.AnalysisProgress;
```

그런데 XAML에서는 다음처럼 바인딩되어 있었다.

```xml
<ProgressBar Value="{Binding AnalysisProgress}" />
```

### 원인

WPF의 일부 컨트롤 속성은 기본 바인딩 모드가 `TwoWay`일 수 있다.

`ProgressBar.Value`도 상황에 따라 UI에서 ViewModel 방향으로 값을 쓰려고 시도할 수 있다.  
하지만 ViewModel의 `AnalysisProgress`는 setter가 없는 읽기 전용 속성이므로 WPF가 값을 쓰려고 할 때 예외가 발생했다.

### 해결

읽기 전용 속성에는 `Mode=OneWay`를 명시했다.

```xml
<ProgressBar Value="{Binding AnalysisProgress, Mode=OneWay}" />
```

### 배운 점

WPF에서는 ViewModel 속성이 읽기 전용일 때 XAML 바인딩 모드를 명시하는 편이 안전하다.

특히 다음 속성들은 기본 바인딩 모드를 확인해야 한다.

- `ProgressBar.Value`
- `Slider.Value`
- `TextBox.Text`
- `ComboBox.SelectedItem`
- `CheckBox.IsChecked`

---

## 3. 문제 2: 화면을 이탈해도 polling이 계속 살아 있음

### 에러 상황

분석 진행 화면에서 대시보드나 다른 화면으로 이동했는데도 기존 polling callback이 계속 도착할 수 있었다.

그 결과 다음 문제가 생길 수 있었다.

- 이미 떠난 화면의 ViewModel이 Session 상태를 덮어씀
- 늦게 도착한 result callback이 현재 화면 상태와 충돌함
- timeout 또는 unknown status 처리가 사용자 이동 후에도 계속 진행됨

### 원인

기존 구조에서는 polling 취소가 명시적인 취소 버튼에만 의존하고 있었다.

즉, 사용자가 다음과 같은 방식으로 화면을 이탈하면 polling 취소 hook이 실행되지 않았다.

- 헤더 메뉴 이동
- 뒤로가기
- 대시보드 이동
- 새 도면 화면 이동

NavigationService가 기존 ViewModel에 화면 이탈 사실을 알려주지 않았기 때문이다.

---

## 4. 해결 방향

### 4-1. ViewModelBase에 화면 이탈 hook 추가

```csharp
public virtual void OnNavigatedFrom()
{
}
```

### 4-2. NavigationService에서 화면 전환 전 호출

```csharp
if (CurrentViewModel is ViewModelBase current)
{
    current.OnNavigatedFrom();
}
```

### 4-3. AnalysisProgressViewModel에서 polling token 취소

```csharp
public override void OnNavigatedFrom()
{
    CancelActivePolling();
}
```

### 4-4. 늦게 도착한 callback guard 추가

```csharp
if (_hasNavigatedAway)
{
    return;
}
```

---

## 5. 정리

WPF MVVM에서 비동기 작업을 화면에 붙일 때는 다음 기준을 지켜야 한다.

- 화면 진입 시 작업 시작
- 화면 이탈 시 작업 취소
- callback 도착 시 현재 화면이 아직 유효한지 확인
- read-only 속성은 `Mode=OneWay` 바인딩 명시
- polling cancellation token은 명시 버튼뿐 아니라 navigation lifecycle에서도 정리

---

## 6. 체크리스트

- [ ] 읽기 전용 ViewModel 속성에 `TwoWay` 바인딩이 걸려 있지 않은가?
- [ ] 화면 이탈 시 async 작업을 취소하는 hook이 있는가?
- [ ] 늦게 도착한 callback이 현재 Session을 덮어쓰지 않는가?
- [ ] NavigationService가 기존 ViewModel의 정리 로직을 호출하는가?
- [ ] 재시도 시 이전 cancellation token이 정리되는가?

---

## 7. 한 줄 요약

WPF MVVM에서 async polling은 버튼 취소만으로는 부족하고, 화면 생명주기와 함께 정리해야 한다.
