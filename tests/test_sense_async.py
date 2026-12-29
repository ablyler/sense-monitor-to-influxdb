import hashlib
import importlib.util
import json
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

import aiohttp
import msgpack
from aiohttp import web
from websockets.asyncio.server import serve as ws_serve

import sense_energy
from sense_energy import asyncsenseable
from sense_energy.asyncsenseable import ASyncSenseable

REPO_ROOT = Path(__file__).resolve().parent.parent

VENDORED_SHA256 = {
    "asyncsenseable.py": "".join(
        (
            "7f058ef112d6f183f453856b0e1f2ba7",
            "2b82dd90dbe0c4a841da08bed843e7e8",
        )
    ),
    "sense_api.py": "".join(
        (
            "b176bf722e6b2e5c37a845155f8910c4",
            "d6f76d77c343b7ad9f2c050df813f548",
        )
    ),
    "sense_exceptions.py": "".join(
        (
            "2a8db2587f20870b64bd24fa264038d0",
            "536561613b227da876b92d7f7c50d6c0",
        )
    ),
    "py.typed": "".join(
        (
            "e3b0c44298fc1c149afbf4c8996fb924",
            "27ae41e4649b934ca495991b7852b855",
        )
    ),
    "LICENSE.txt": "".join(
        (
            "cb733d47bdde3e546b5692640a83a558",
            "872ff996af1f549449b23ad7e3a0cd3e",
        )
    ),
}


def _pack_frame(msg_type: str, epoch: int, payload: dict) -> bytes:
    parts = [
        msgpack.packb(msg_type),
        msgpack.packb(epoch),
        msgpack.packb(payload),
    ]
    return b"".join(part for part in parts if isinstance(part, bytes))


class SenseOfflineRegressionTests(unittest.IsolatedAsyncioTestCase):
    def test_no_orjson_in_lockfile_or_runtime(self) -> None:
        lock_path = REPO_ROOT / "Pipfile.lock"
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        for section in ("default", "develop"):
            self.assertNotIn("orjson", lock_data.get(section, {}))
            self.assertNotIn("sense-energy", lock_data.get(section, {}))

        self.assertNotIn("orjson", sys.modules)
        self.assertIsNone(importlib.util.find_spec("orjson"))
        self.assertFalse(hasattr(sense_energy, "SenseLink"))
        self.assertEqual(
            Path(sense_energy.__file__).resolve().parent,
            REPO_ROOT / "sense_energy",
        )

    def test_vendored_upstream_files_unmodified(self) -> None:
        vendor_dir = REPO_ROOT / "sense_energy"
        for name, expected in VENDORED_SHA256.items():
            data = (vendor_dir / name).read_bytes()
            actual = hashlib.sha256(data).hexdigest()
            self.assertEqual(actual, expected, f"Mismatch for {name}")

    async def test_async_auth_and_realtime_stream_offline(self) -> None:
        auth_requests = []
        device_requests = []
        ws_headers = []
        ws_paths = []

        async def handle_auth(request: web.Request) -> web.Response:
            form = await request.post()
            auth_requests.append(
                {
                    "email": form.get("email"),
                    "password": form.get("password"),
                    "device_id": request.headers.get("x-sense-device-id"),
                }
            )
            return web.json_response(
                {
                    "access_token": "tok-test-123",
                    "user_id": "user-42",
                    "refresh_token": "ref-test-456",
                    "monitors": [{"id": "mon-99"}],
                }
            )

        async def handle_devices(request: web.Request) -> web.Response:
            device_requests.append(request.headers.get("Authorization"))
            return web.json_response(
                {
                    "devices": [
                        {
                            "id": "dev-1",
                            "name": "Heat Pump",
                            "icon": "heat",
                            "tags": {"DeviceListAllowed": True},
                        }
                    ]
                }
            )

        app = web.Application()
        app.router.add_post("/apiservice/api/v1/authenticate", handle_auth)
        app.router.add_get(
            "/apiservice/api/v1/app/monitors/mon-99/devices/overview",
            handle_devices,
        )

        sock = socket.create_server(("127.0.0.1", 0))
        http_port = sock.getsockname()[1]
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.SockSite(runner, sock)
        await site.start()

        sample_payload = {
            "w": 1234.5,
            "channels": [600.25, 634.25],
            "devices": [{"id": "dev-1", "name": "Heat Pump", "w": 950.0}],
        }

        async def ws_handler(websocket) -> None:
            ws_paths.append(websocket.request.path)
            ws_headers.append(websocket.request.headers.get("Accept"))
            hello = _pack_frame("hello", 1700000000, {"version": "1.0"})
            rt = _pack_frame("realtime_update", 1700000001, sample_payload)
            await websocket.send(hello + rt)

        received = []
        try:
            async with ws_serve(ws_handler, "127.0.0.1", 0) as ws_server:
                ws_port = ws_server.sockets[0].getsockname()[1]
                api_url = f"http://127.0.0.1:{http_port}/apiservice/api/v1/"
                ws_url = (
                    f"ws://127.0.0.1:{ws_port}"
                    "/monitors/%s/realtimefeed?access_token=%s"
                )

                with (
                    mock.patch.object(asyncsenseable, "API_URL", api_url),
                    mock.patch.object(asyncsenseable, "WS_URL", ws_url),
                    mock.patch.dict(sys.modules, {"orjson": None}),
                ):
                    async with aiohttp.ClientSession() as session:
                        sense = ASyncSenseable(
                            api_timeout=5,
                            wss_timeout=5,
                            client_session=session,
                        )
                        await sense.authenticate("test@example.com", "pw")
                        with mock.patch.object(sense, "ssl_context", None):
                            await sense.async_realtime_stream(
                                received.append, single=True
                            )

                expected_path = (
                    "/monitors/mon-99/realtimefeed?access_token=tok-test-123"
                )
                self.assertEqual(len(auth_requests), 1)
                self.assertEqual(auth_requests[0]["email"], "test@example.com")
                self.assertEqual(auth_requests[0]["password"], "pw")
                self.assertTrue(auth_requests[0]["device_id"])
                self.assertEqual(device_requests, ["bearer tok-test-123"])
                self.assertEqual(ws_paths, [expected_path])
                self.assertEqual(ws_headers, ["application/x-msgpack"])
                self.assertEqual(received, [sample_payload])
                self.assertEqual(sense.active_power, 1234.5)
                self.assertEqual(sense.active_devices, ["Heat Pump"])
        finally:
            await runner.cleanup()

    def test_entrypoint_realtime_callback_writes_points(self) -> None:
        env = {
            "SENSE_MONITOR_NAME": "geothermal",
            "SENSE_USERNAME": "user@example.com",
            "SENSE_PASSWORD": "secret",
            "INFLUXDB_URL": "http://127.0.0.1:8086",
            "INFLUXDB_TOKEN": "tok",
            "INFLUXDB_ORG": "my-org",
            "INFLUXDB_BUCKET": "my-bucket",
        }
        fake_write_api = mock.MagicMock()
        fake_client = mock.MagicMock()
        fake_client.write_api.return_value = fake_write_api

        spec = importlib.util.spec_from_file_location(
            "sense_monitor_to_influxdb_test",
            REPO_ROOT / "sense-monitor-to-influxdb.py",
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("Failed to load entrypoint module")
        module = importlib.util.module_from_spec(spec)

        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch(
                "influxdb_client.client.influxdb_client.InfluxDBClient",
                return_value=fake_client,
            ),
        ):
            spec.loader.exec_module(module)

        module.realtime_callback(
            {
                "devices": [{"id": "dev-1", "name": "Heat Pump", "w": 950.0}],
                "channels": [600.25, 634.25],
            }
        )

        fake_write_api.write.assert_called_once()
        bucket, org, records = fake_write_api.write.call_args.args
        self.assertEqual(bucket, "my-bucket")
        self.assertEqual(org, "my-org")
        self.assertEqual(len(records), 3)
        lines = [record.to_line_protocol() for record in records]
        self.assertTrue(lines[0].startswith("sense_devices,"))
        self.assertTrue(lines[1].startswith("sense_channel,channel=0,"))
        self.assertTrue(lines[2].startswith("sense_channel,channel=1,"))


if __name__ == "__main__":
    unittest.main()
