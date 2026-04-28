using System;

namespace frontend.Models;

/// <summary>
/// 회원가입 신청이 접수된 직후 "계정 생성 신청 완료" 화면이 표시할 정보 묶음.
/// SignUpViewModel 이 가입 성공 직후 AppSession 에 보관하고,
/// SignUpCompleteViewModel 이 화면 진입 시 읽어 사용한다.
/// 불변(record) 으로 만들어 화면 간 우발적 변형을 방지한다.
/// </summary>
public sealed record SignUpCompletionInfo
{
    public SignUpCompletionInfo(
        string name,
        string email,
        string departmentName,
        DateTimeOffset submittedAt)
    {
        Name = name;
        Email = email;
        DepartmentName = departmentName;
        SubmittedAt = submittedAt;
    }

    /// <summary>입력한 성함.</summary>
    public string Name { get; init; }

    /// <summary>입력한 사내 이메일(login_id).</summary>
    public string Email { get; init; }

    /// <summary>선택한 부서의 표시명. department_id(UUID) 가 아닌 사람이 읽을 수 있는 이름.</summary>
    public string DepartmentName { get; init; }

    /// <summary>가입 신청 접수 시각(클라이언트 시각). 화면 표기는 "yyyy-MM-dd HH:mm" 형식 사용.</summary>
    public DateTimeOffset SubmittedAt { get; init; }
}
