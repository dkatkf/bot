"""Read-only public Wiki with a non-privileged, bot-managed lifecycle."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
import re
import tempfile

from aiohttp import ClientSession, ClientTimeout, web
from discord.ext import commands

logger = logging.getLogger(__name__)
AUTHORIZED_USER_ID = 1077917918844694528
HOST = "127.0.0.1"
PORT = 8095
COMMIT_URL = "https://api.github.com/repos/EFCTO/bot/commits/main"
RAW_ROOT = "https://raw.githubusercontent.com/EFCTO/bot"
ASSETS = {
    "/": ("wiki/templates/index.html", "text/html"),
    "/static/style.css": ("wiki/static/style.css", "text/css"),
    "/static/wiki.js": ("wiki/static/wiki.js", "application/javascript"),
}
MAX_ASSET = 512 * 1024
MAX_CACHE = 4 * 1024 * 1024
SHA_RE = re.compile(r"[0-9a-f]{40}")


def authorized(ctx):
    return (
        ctx.author.id == AUTHORIZED_USER_ID
        and not ctx.author.bot
        and ctx.guild is not None
        and ctx.prefix == "!"
    )


def cache_path():
    # The production bot provides runtime_path; the legacy public fork does not.
    from config import __dict__ as config
    runtime_path = config.get("runtime_path")
    if callable(runtime_path):
        return Path(runtime_path("data", "wiki_public_cache.json"))
    return Path(__file__).resolve().parents[1] / "data" / "wiki_public_cache.json"


def validate_snapshot(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("sha"), str):
        raise ValueError("Invalid Wiki snapshot")
    if not SHA_RE.fullmatch(snapshot["sha"]):
        raise ValueError("Invalid Wiki revision")
    assets = snapshot.get("assets")
    if not isinstance(assets, dict) or set(assets) != set(ASSETS):
        raise ValueError("Invalid public asset manifest")
    for content in assets.values():
        if not isinstance(content, str) or not content or len(content.encode("utf-8")) > MAX_ASSET:
            raise ValueError("Invalid asset size")
    return snapshot


async def read_limited(session, url, limit):
    async with session.get(url, allow_redirects=False) as response:
        if response.status != 200:
            raise RuntimeError(f"GitHub returned HTTP {response.status}")
        if response.content_length is not None and response.content_length > limit:
            raise ValueError("GitHub response too large")
        data = bytearray()
        async for chunk in response.content.iter_chunked(16384):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError("GitHub response too large")
        return bytes(data)


async def fetch_snapshot():
    # Only public static files; never import or execute downloaded Python,
    # run git/sudo, install packages, or accept a user-supplied URL.
    timeout = ClientTimeout(total=25, connect=10)
    async with ClientSession(timeout=timeout, trust_env=False, headers={
        "User-Agent": "TarakWiki-PublicAssets/1.0"
    }) as session:
        metadata = json.loads(await read_limited(session, COMMIT_URL, MAX_ASSET))
        sha = metadata.get("sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            raise ValueError("Invalid GitHub commit SHA")
        assets = {}
        for route, (path, _) in ASSETS.items():
            payload = await read_limited(session, f"{RAW_ROOT}/{sha}/{path}", MAX_ASSET)
            assets[route] = payload.decode("utf-8")
    return validate_snapshot({"sha": sha, "assets": assets})


def load_snapshot(path):
    with path.open("rb") as stream:
        payload = stream.read(MAX_CACHE + 1)
    if len(payload) > MAX_CACHE:
        raise ValueError("Wiki cache too large")
    return validate_snapshot(json.loads(payload))


def save_snapshot(path, snapshot):
    validate_snapshot(snapshot)
    data = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_CACHE:
        raise ValueError("Wiki cache too large")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".wiki-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


@web.middleware
async def security_headers(request, handler):
    response = await handler(request)
    response.headers.update({
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'; object-src 'none'"
        ),
    })
    return response


class WikiDeploy(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._snapshot = None
        self._runner = None
        self._path = cache_path()
        self._closing = False

    def create_app(self):
        app = web.Application(middlewares=[security_headers], client_max_size=1024)

        async def health(request):
            if self._snapshot is None:
                return web.json_response({"status": "offline"}, status=503)
            return web.json_response({
                "service": "Tarak Wiki", "status": "online",
                "revision": self._snapshot["sha"],
            })

        async def asset(request):
            if self._snapshot is None:
                raise web.HTTPServiceUnavailable()
            route = request.path
            return web.Response(text=self._snapshot["assets"][route],
                                content_type=ASSETS[route][1], charset="utf-8")

        app.router.add_get("/health", health)
        for route in ASSETS:
            app.router.add_get(route, asset)
        return app

    async def _start(self):
        if self._runner is not None:
            return
        runner = web.AppRunner(self.create_app(), access_log=None)
        try:
            await runner.setup()
            await web.TCPSite(runner, HOST, PORT, reuse_port=False).start()
        except BaseException:
            await runner.cleanup()
            raise
        self._runner = runner

    async def _stop(self):
        runner, self._runner = self._runner, None
        if runner is not None:
            await runner.cleanup()

    async def _check_health(self, sha):
        async with ClientSession(timeout=ClientTimeout(total=5), trust_env=False) as session:
            async with session.get(f"http://{HOST}:{PORT}/health", allow_redirects=False) as response:
                if response.status != 200:
                    raise RuntimeError("Wiki health check failed")
                data = await response.json()
                if data.get("service") != "Tarak Wiki" or data.get("status") != "online" or data.get("revision") != sha:
                    raise RuntimeError("Unexpected Wiki health response")

    async def cog_load(self):
        # Restore only an already deployed cache. No network or privilege changes
        # at bot startup. A port collision must not prevent the bot from loading.
        try:
            self._snapshot = await asyncio.to_thread(load_snapshot, self._path)
        except FileNotFoundError:
            return
        except Exception:
            logger.exception("Could not restore Wiki cache")
            return
        try:
            await self._start()
            await self._check_health(self._snapshot["sha"])
        except Exception:
            await self._stop()
            self._snapshot = None
            logger.exception("Could not start Wiki; check port 8095")

    async def cog_unload(self):
        self._closing = True
        async with self._lock:
            await self._stop()

    async def _deploy(self):
        candidate = await fetch_snapshot()
        if self._closing:
            raise RuntimeError("Wiki cog is unloading")
        previous = self._snapshot
        was_running = self._runner is not None
        try:
            # Start before switching on initial deploy; a collision leaves the
            # existing service untouched. Snapshot updates are a single assignment.
            await self._start()
            self._snapshot = candidate
            await self._check_health(candidate["sha"])
            await asyncio.to_thread(save_snapshot, self._path, candidate)
        except BaseException:
            self._snapshot = previous
            if not was_running:
                await self._stop()
            raise
        return candidate["sha"]

    @commands.command(name="deploy_dash", hidden=True, ignore_extra=False)
    async def deploy_dash(self, ctx):
        if not authorized(ctx):
            await ctx.send("❌ Wiki 배포 권한이 없습니다.")
            return
        if self._closing or self._lock.locked():
            await ctx.send("⏳ Wiki 배포 중이거나 리로드 중입니다.")
            return
        async with self._lock:
            logger.info("Public Wiki deploy requested by Discord user %s", ctx.author.id)
            await ctx.send("⏳ Wiki 공개 문서 배포 중 (sudo 및 봇 재시작 없음)")
            try:
                sha = await self._deploy()
            except Exception:
                logger.exception("Public Wiki deploy failed")
                await ctx.send("❌ Wiki 배포 실패: GitHub 연결, 캐시 쓰기 또는 8095 포트를 확인하세요. 기존 서비스는 건드리지 않았습니다.")
                return
            await ctx.send(
                f"✅ Wiki 배포 및 로컬 헬스체크 완료 (`{sha[:7]}`): "
                "https://wiki.tarakbot.xyz/\n외부 접속은 Cloudflare 경로 설정이 필요합니다."
            )


async def setup(bot):
    await bot.add_cog(WikiDeploy(bot))
