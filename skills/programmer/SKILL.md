---
name: programmer
description: "코드 파일 읽기·쓰기, 코드 식별자·파일·폴더 이름 제안·검토에 사용. 언어별 코딩 규칙, 컨벤션 검사, 명명 취향을 연결한다."
---

# 코딩 규칙과 명명

## 언어별 규칙

코드를 쓸 때만 적용한다. 표에 없는 언어는 프로젝트의 기존 스타일을 따른다.

| 언어 | 규칙 | 구현 뒤 컨벤션 검토·수정 | 자동 검사 |
| --- | --- | --- | --- |
| C# / Unity | [규칙](conventions/csharp.md) | [전담 에이전트](references/csharp-convention-agent.md) | [검사 도구](references/csharp-tool.md) |
| Rust | [규칙](conventions/rust.md) | [전담 에이전트](references/rust-convention-agent.md) | [검사 도구](references/rust-tool.md) |

- 런타임이 서브에이전트와 모델 선택을 지원하면 변경한 파일의 컨벤션 처리를 전담 에이전트에 맡긴다. 정상 완료되면 호출자는 같은 검토와 검사를 반복하지 않는다.
- 서브에이전트나 지정 모델을 쓸 수 없거나 전담 처리가 실패하면 현재 에이전트가 같은 범위를 직접 처리한다.
- 검사 도구 문서는 실제로 검사를 돌리는 쪽만 읽는다.

## 그 밖의 규칙

- 이름을 제안·변경·검토할 때는 [명명 취향](references/naming-preferences.md)을 적용한다.
- 개별 해제와 `All` 해제가 같은 소유 컬렉션을 정리하는 코드에는 [소유 컬렉션 일괄 정리](references/owned-collection-cleanup.md)를 적용한다.
