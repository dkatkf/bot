# Tarak Wiki — Phase 1

읽기 전용 Wiki 초기 버전입니다. 독립 실행 및 봇 관리형 배포를 지원합니다.
봇 관리형 모드는 운영체제 관리자 권한을 변경하지 않습니다.

## 로컬 실행 (레포지토리 루트에서)

```sh
python -m venv .venv
.venv/bin/python -m pip install -r wiki/requirements.txt
.venv/bin/python -m wiki.server
```

브라우저에서 http://127.0.0.1:8095/ 접속.
상태 확인: http://127.0.0.1:8095/health

## 테스트

```sh
.venv/bin/python -m unittest wiki.test_server -v
```

## 운영 배포

기본 Discord 배포 방식: [관리자 권한 없이 Wiki 배포](deploy/BOT_MANAGED.md).
독립 서비스가 필요한 경우: [systemd 설치, 업데이트, DNS/HTTPS 설정](deploy/README.md).
동일 포트에서 두 방식을 동시에 실행하지 마세요.

- 기존 dash.tarakbot.xyz 설정은 그대로 유지합니다.
- 공개 문서와 공개 정적 리소스만 구현되어 있습니다.
- Discord OAuth2, 계정/역할별 문서 접근 제어 및 !website_developer 명령은
  운영 봇의 실제 최신 코드와 권한 모델을 검토한 뒤 별도 단계에서 구현합니다.
- 공개 GitHub 레포에는 비공개 문서, Discord OAuth 비밀키, 토큰, 운영 데이터 및
  권한 DB를 커밋하지 마세요. 제한 문서는 별도의 비공개 저장소/운영 경로에 두고
  서버 측 권한 검사를 통해서만 제공해야 합니다.
