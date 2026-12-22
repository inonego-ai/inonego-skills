---
name: dev-unity
description: "Unity 테스트의 추가·이동·이름 짓기와 asmdef/asmref 구성, 기존 셰이더·절차적 렌더링의 Unity 이식, 씬·프리팹 저장 작업에 사용. 코드 작업에서는 `programmer`와 함께 적용한다."
---

# Unity 개발

- Unity 테스트를 추가하거나 옮길 때는 [테스트 배치와 작성 규칙](references/testing.md)을 적용한다. 테스트 변경이 승인된 경우에만 한다.
- 기존 셰이더나 절차적 렌더링 구현을 Unity로 옮길 때는 [셰이더 원본 이식](references/shader-porting.md)을 적용한다.
- 씬이나 프리팹을 저장한 뒤에는 자동 직렬화로 요청 밖 변경이 섞였는지 확인하고 기존 사용자 변경을 보존한다.
