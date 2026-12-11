> **선택적 독립 서비스 방식 (관리자 설치 필요)**: 현재 기본 Discord Cog는 [bot-managed 모드](../BOT_MANAGED.md)를 사용합니다. 아래 sudo 트리거는 이전 구현의 설명이며 현재 Cog와 직접 연결되지 않습니다. 두 방식은 동일 포트를 공유하므로 동시에 실행하지 마세요.

# Discord에서 Wiki 원격 배포

!deploy_dash 명령은 이름과 달리 **Wiki만** 배포합니다.
실행 가능 계정은 Discord ID 1077917918844694528 한 명입니다.
서버 관리자/봇 오너 역할이라고 자동 허용되지 않으며 DM과 /deploy_dash는 거부합니다.
명령에 URL, 셸 명령, 브랜치, 경로 등 인자를 받을 수 없습니다.

## 운영 서버 관리자: 최초 1회 설치

운영 봇과 같은 Linux/systemd 호스트에 배포합니다. 봇은 root가 아닌
별도의 일반 OS 계정으로 실행되어야 합니다. Git, Python3+venv, curl, sudo,
util-linux 및 useradd가 필요합니다. 기존 수동 배포용 deploy.sh와 동시에
설치하지 마세요. 이미 설치된 경로나 서비스가 있으면 자동 설치는 중단되며
관리자가 마이그레이션해야 합니다.

검토 후 병합된 커밋의 소스를 받아 관리자 권한으로 다음을 실행합니다.
BOT_LINUX_USER는 Discord 이름이 아니라 **현재 봇 프로세스의 OS 사용자명**입니다.

```sh
git clone -b main https://github.com/EFCTO/bot.git ~/tarak-wiki-src
cd ~/tarak-wiki-src
sudo bash wiki/deploy/remote/install.sh BOT_LINUX_USER
```

설치가 끝나면 운영 봇에 cogs/wiki_deploy.py를 복사하고 기존 load_cogs()
목록에 "cogs.wiki_deploy"를 추가한 뒤 운영자의 승인 하에 봇을 재시작하세요.
최신 운영 봇에서 이미 ! 접두어를 지원하면 접두어 변경은 불필요합니다.
이 공개 포크의 오래된 bot.py 전체를 비공개 운영 봇에 덮어쓰지 마세요.

봇 서비스의 NoNewPrivileges 등 sudo 실행을 막는 환경에서는 이 방식이
작동하지 않습니다. 관리자에게 별도의 승인된 실행 연결을 요청하세요.
보안을 위해 제한을 무작정 해제하거나 봇에 전체 sudo 권한을 주지 마세요.
sudoers 정책은 관리자가 검토하며, 기존 봇 계정의 다른 권한은 변경하지 않습니다.

## 동작

Discord에서 !deploy_dash 실행 → 고정 sudo 명령 → tarak-wiki-deploy.service →
별도 비특권 배포 계정이 고정 공개 레포 main을 fetch → wiki/만 새 릴리스에 추출 →
venv/테스트 → Wiki 서비스 재시작 및 헬스체크 → 일반 실패 시 이전 버전 복구 시도.
운영 중 강제 종료/타임아웃/서버 장애가 발생하면 수동 점검이 필요합니다.
배포 계정은 Wiki 서비스 restart/stop만 sudo로 실행할 수 있습니다.
봇 계정은 배포 서비스 start만 허용됩니다. 내려받은 레포 코드는 root로 실행하지 않습니다.
설치된 worker와 systemd unit, sudoers는 root 소유로 유지되며 업데이트 대상이 아닙니다.
배포 계정과 Wiki 런타임 계정은 분리합니다.

기존 dash.tarakbot.xyz 설정은 건드리지 않습니다. Cloudflare Tunnel에
wiki.tarakbot.xyz → http://127.0.0.1:8095 경로가 별도로 등록되어야 합니다.
최종 HTTPS 접속은 별도 확인이 필요합니다.

```sh
systemctl status tarak-wiki-deploy tarak-wiki --no-pager
journalctl -u tarak-wiki-deploy -n 100 --no-pager
curl -fsS http://127.0.0.1:8095/health
cat /opt/tarak-wiki/current/REVISION
```

이후 main에 병합된 Wiki 변경은 동일 명령으로 배포됩니다. 릴리스는 자동 삭제하지
않습니다. 오래된 릴리스 정리, 고정 worker 갱신, 계정 권한 회수는 관리자 작업입니다.
GitHub main의 쓰기 권한은 Wiki 코드 배포 권한과 연결되므로 신뢰 가능한 개발자만
쓰기 권한을 가지도록 하고, 브랜치 보호/리뷰를 적용하세요. 비공개 자료나 토큰은
공개 레포에 커밋하지 마세요.
