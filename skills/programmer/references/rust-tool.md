# Rust 구조·컨벤션 검사 도구

Rust 파일을 수정한 실제 컨벤션 담당 주체가 사용한다. [Rust 규칙](../conventions/rust.md)을 기준으로 하되 자동 검사 결과는 의미적 검토를 대신하지 않는다.

## 실행

`scripts/rust-tool.ps1`은 Python 3, `tree-sitter`, `tree-sitter-rust`를 필요로 한다. 설치되지 않았다면 도구가 종료 코드 4로 실패하며 검사 성공으로 간주하지 않는다.

```powershell
scripts/rust-tool.ps1 inspect src/lib.rs
scripts/rust-tool.ps1 check src/lib.rs src/mod.rs
scripts/rust-tool.ps1 review src --format json --timing
```

- `inspect`: 분석 가능한 선언, 문서 주석, region 구조를 표시한다.
- `check`: BLOCK_HEADER, 공개 선언 문서화, 상하 구분선·폭·경계, region, 기본 import 그룹, Rust 선언 이름의 기본 casing을 검사한다.
- `review`: inspect와 check 결과를 함께 반환한다.
- 파일 또는 디렉터리를 하나 이상 받고 `.git`, `target`, `bin`, `obj` 등 빌드 디렉터리와 symlink 하위를 제외한다. 중복 경로는 한 번만 검사한다.
- `--format text|json`(기본 text), `--timing`(stderr 출력)을 지원한다. 검사 전후 파일은 수정하지 않는다.
- 종료 코드: `0` ERROR 없음, `1` 컨벤션 위반, `2` 구문/입력 분석 오류, `3` 잘못된 인수, `4` 환경·도구 실패. 파싱 오류 파일에는 불완전한 AST 기반 진단을 계산하지 않는다.
- Rust 전용 커스텀 진단 ID에는 `RUST-HEADER`, `RUST-DOC`, `RUST-REGION`, `RUST-USE`, `RUST-NAME` 접두어를 사용한다.
- 구성은 `scripts/rust-tool.py` 진입점, `scripts/rust-tool/cli.py` 명령 처리, `analysis.py` AST·구조 분석, `rules.py` 컨벤션 규칙으로 나눈다. 기존 실행 경로를 유지한다.
- 자동 검사기는 문법만으로 확정할 수 있는 기계적 위반을 진단한다. 코드의 의미·ABI·Rustdoc 확장·매크로·특수 속성·변경 범위는 전담 에이전트가 검토한다.

## 보완 검사

```powershell
cargo fmt --all -- --check
cargo clippy --all-targets -- -D warnings
cargo test
```

- Cargo 프로젝트에서 기존 `rustfmt.toml`, `clippy.toml` 및 프로젝트 빌드 설정을 우선한다.
- 임의 파일만 확인할 때는 `rustfmt --check File.rs`가 가능하지만 모듈·edition·toolchain 문맥을 함께 확인한다.
- `cargo fmt`(검사 옵션 없음)는 파일을 변경하므로 수정 권한과 범위가 허용할 때만 실행한다.
- `missing_docs` lint는 비공개 소유 범위 안의 명시적 `pub`, 구분선 경계, 주석 길이를 모두 대체하지 못한다.
- `rustfmt`와 Clippy는 규칙의 일부만 자동 검사한다. 멤버 응집도, 부작용, 소유권, `unsafe`, 패닉, 인터페이스 호환성은 직접 검토한다.
- 전체 프로젝트 클리피·테스트 비용이 크면 수정 범위에 비례하는 좁은 검증부터 수행한다.
- `--no-build`는 제공하지 않는다. Python 검사기에 빌드 단계가 없기 때문이다.
