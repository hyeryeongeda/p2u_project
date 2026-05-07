# [TIL] 권한 UI에서 Role Policy와 Resource Owner Policy를 섞으면 안 된다

## 1. 배경

도면 공유 패널과 권한 관련 메뉴를 구현하면서 FE 권한 가드와 BE 권한 정책이 어긋나는 문제가 발생했다.

처음에는 `ADMIN/MANAGER`가 권한 관리 메뉴를 볼 수 있으면 공유 생성/회수도 가능하다고 생각했지만, 실제 백엔드 정책은 더 세분화되어 있었다.

---

## 2. 에러 상황

도면 상세 공유 패널에서 다음 문제가 발생할 수 있었다.

- MANAGER에게 허용되지 않는 공유 생성/회수 UI가 보임
- ENGINEER owner에게 필요한 공유 관리 UI가 숨겨질 수 있음
- 권한 없는 사용자가 공유 목록 API를 호출해 403을 볼 수 있음
- 메뉴 Visibility는 숨겨졌지만 Command는 직접 실행 가능할 수 있음

---

## 3. 원인

역할 기반 정책과 리소스별 mutation 정책을 같은 정책으로 처리했다.

### 역할 기반 메뉴 정책

```text
ADMIN || MANAGER
```

이 정책은 관리자/매니저용 메뉴를 보여줄지 판단하는 데 사용된다.

### 도면 공유 mutation 정책

```text
ADMIN || owner
```

이 정책은 특정 도면에 대해 공유 생성/회수 권한이 있는지 판단하는 데 사용된다.

두 정책은 비슷해 보이지만 완전히 다르다.

---

## 4. 잘못된 구조

처음에는 공통 정책인 `UserRolePolicy.CanManageDrawingAccess()`를 도면 상세 공유 패널의 생성/회수 조건에도 재사용했다.

```csharp
UserRolePolicy.CanManageDrawingAccess(Session.CurrentUserRole)
```

이렇게 하면 다음 문제가 생긴다.

```text
MANAGER
→ 메뉴 접근은 가능할 수 있음
→ 하지만 특정 도면 grant mutation은 owner가 아니면 불가능할 수 있음

ENGINEER owner
→ 관리자 메뉴 접근은 불가능
→ 하지만 자기 도면 공유 관리는 가능해야 할 수 있음
```

---

## 5. 해결

도면 상세 공유 패널에는 별도 정책을 추가했다.

```csharp
public bool CanManageCurrentDrawingShare =>
    UserRolePolicy.IsAdmin(Session.CurrentUserRole)
    || IsCurrentDrawingOwner;
```

그리고 다음 기준을 이 속성으로 통일했다.

- 공유 패널 표시 여부
- 공유 생성 버튼 활성화
- 공유 회수 버튼 활성화
- 공유 목록 API 호출 여부

권한이 없으면 공유 목록 API도 호출하지 않도록 했다.

```csharp
if (!CanManageCurrentDrawingShare)
{
    return;
}
```

---

## 6. Command 가드도 함께 보강

### 문제

메뉴는 Visibility로 숨겨져 있어도 Command 자체에는 CanExecute 조건이 없었다.

즉, UI에서는 안 보여도 직접 실행 경로가 남을 수 있었다.

### 해결

`RelayCommand` 생성 시 CanExecute 조건을 추가했다.

```csharp
ManageAccessCommand = new RelayCommand(
    execute: OpenManageAccess,
    canExecute: () => UserRolePolicy.CanManageDrawingAccess(Session.CurrentUserRole));
```

세션 role 변경 시에는 command 상태를 갱신했다.

```csharp
ManageAccessCommand.RaiseCanExecuteChanged();
```

---

## 7. 표시 라벨도 정책 의미에 맞게 수정

`GET /api/v1/drawings?scope=visible`은 단순 “부서 도면”이 아니라 사용자가 접근 가능한 도면을 의미했다.

따라서 사용자 표시 문구를 다음처럼 정리했다.

```text
부서 도면
→ 접근 가능한 도면
```

enum 이름은 호환성을 위해 유지하더라도, 사용자에게 보이는 라벨은 실제 API 의미에 맞춰야 한다.

---

## 8. 배운 점

권한은 하나의 boolean으로 처리하면 위험하다.

최소한 다음 정책은 분리해야 한다.

```text
화면 접근 권한
메뉴 표시 권한
리소스 조회 권한
리소스 생성/수정/삭제 권한
owner 기반 권한
```

특히 FE guard는 보안의 최종 방어선은 아니지만, 백엔드 정책과 다르면 사용자 경험이 나빠진다.

- 권한 없는 버튼이 보임
- 누르면 403 발생
- 권한 있는 사용자인데 UI가 숨겨짐
- 실제 정책과 다른 용어가 화면에 표시됨

---

## 9. 체크리스트

- [ ] 메뉴 표시 정책과 리소스 mutation 정책을 분리했는가?
- [ ] `ADMIN/MANAGER`와 `ADMIN/owner`를 혼동하지 않았는가?
- [ ] Visibility뿐 아니라 Command CanExecute도 막았는가?
- [ ] 세션 role 변경 시 Command 상태가 갱신되는가?
- [ ] 권한이 없을 때 불필요한 API 호출을 하지 않는가?
- [ ] API scope 라벨이 사용자에게 정확한 의미로 표시되는가?
- [ ] owner id가 없을 때 안전하게 false 처리하는가?

---

## 10. 한 줄 요약

권한 UI는 역할 기반 정책과 리소스 owner 기반 정책을 분리해야 FE와 BE 계약이 어긋나지 않는다.
