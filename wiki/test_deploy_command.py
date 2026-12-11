import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer
from cogs.wiki_deploy import (
    ASSETS, AUTHORIZED_USER_ID, WikiDeploy, validate_snapshot,
    save_snapshot, load_snapshot,
)


def snapshot(sha="a" * 40):
    return {"sha": sha, "assets": {route: "public content" for route in ASSETS}}


def context(user=AUTHORIZED_USER_ID, prefix="!", guild=True, bot=False):
    return SimpleNamespace(
        author=SimpleNamespace(id=user, bot=bot),
        guild=object() if guild else None,
        prefix=prefix, send=AsyncMock(),
    )


class DeployTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with patch("cogs.wiki_deploy.cache_path", return_value=Path(self.tmp.name) / "cache.json"):
            self.cog = WikiDeploy(None)

    async def test_denied(self):
        for ctx in (context(user=1), context(prefix="/"), context(guild=False), context(bot=True)):
            with patch.object(self.cog, "_deploy", new_callable=AsyncMock) as deploy:
                await self.cog.deploy_dash.callback(self.cog, ctx)
                deploy.assert_not_awaited()

    async def test_allowed(self):
        ctx = context()
        with patch.object(self.cog, "_deploy", new_callable=AsyncMock, return_value="a" * 40) as deploy:
            await self.cog.deploy_dash.callback(self.cog, ctx)
            deploy.assert_awaited_once_with()
            self.assertIn("헬스체크 완료", ctx.send.await_args.args[0])

    async def test_failure_not_success(self):
        ctx = context()
        with patch.object(self.cog, "_deploy", new_callable=AsyncMock, side_effect=RuntimeError):
            await self.cog.deploy_dash.callback(self.cog, ctx)
            self.assertIn("배포 실패", ctx.send.await_args.args[0])

    async def test_snapshot_cache(self):
        save_snapshot(self.cog._path, snapshot())
        self.assertEqual(load_snapshot(self.cog._path), snapshot())
        with self.assertRaises(ValueError):
            validate_snapshot({"sha": "a" * 40, "assets": {"/secret": "private"}})

    async def test_public_routes_only(self):
        self.cog._snapshot = snapshot()
        async with TestClient(TestServer(self.cog.create_app())) as client:
            response = await client.get("/")
            self.assertEqual(await response.text(), "public content")
            self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
            response = await client.get("/health")
            self.assertEqual((await response.json())["revision"], "a" * 40)
            for path in ("/.env", "/wiki/server.py", "/data/wiki_public_cache.json"):
                self.assertEqual((await client.get(path)).status, 404)
            self.assertEqual((await client.post("/")).status, 405)

    async def test_rollback_when_health_fails(self):
        previous = snapshot("b" * 40)
        self.cog._snapshot = previous
        self.cog._runner = object()
        with patch("cogs.wiki_deploy.fetch_snapshot", new_callable=AsyncMock, return_value=snapshot()), patch.object(self.cog, "_check_health", new_callable=AsyncMock, side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                await self.cog._deploy()
        self.assertIs(self.cog._snapshot, previous)
        self.assertFalse(self.cog._path.exists())

    async def test_first_install_and_cache_restore(self):
        with patch("cogs.wiki_deploy.fetch_snapshot", new_callable=AsyncMock, return_value=snapshot()), patch.object(self.cog, "_start", new_callable=AsyncMock), patch.object(self.cog, "_check_health", new_callable=AsyncMock):
            self.assertEqual(await self.cog._deploy(), "a" * 40)
            self.assertEqual(load_snapshot(self.cog._path), snapshot())
            self.cog._snapshot = None
            await self.cog.cog_load()
            self.assertEqual(self.cog._snapshot, snapshot())
