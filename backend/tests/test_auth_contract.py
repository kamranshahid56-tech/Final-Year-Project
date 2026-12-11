import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID

os.environ.setdefault("SUPABASE_URL", "https://supabase.example.test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:password@localhost/test")
os.environ.setdefault("REDIS_HOST", "127.0.0.1")
os.environ.setdefault("REDIS_PORT", "6379")
os.environ.setdefault("REDIS_PASSWORD", "")

from fastapi import HTTPException  # noqa: E402

from app.api.deps.deps import (  # noqa: E402
    AuthenticatedUser,
    get_admin_user,
    get_current_user,
)
from app.api.routes.meeting.meeting import schedule  # noqa: E402
from app.schemas.meeting import (  # noqa: E402
    MeetingScheduleRequest,
    MeetingScheduleResponse,
)


class _FakeResponse:
    status_code = 200

    @staticmethod
    def json():
        return {
            "id": "123e4567-e89b-12d3-a456-426614174000",
            "email": "buyer@example.test",
        }


class _FakeAsyncClient:
    request_headers = None

    def __init__(self, **_kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, _url, headers):
        type(self).request_headers = headers
        return _FakeResponse()


class TestAuthContract(unittest.IsolatedAsyncioTestCase):
    async def test_supabase_auth_endpoint_resolves_bearer_user(self):
        with patch("app.api.deps.deps.httpx.AsyncClient", _FakeAsyncClient):
            user = await get_current_user("Bearer valid-access-token")

        self.assertEqual(
            user.id, UUID("123e4567-e89b-12d3-a456-426614174000")
        )
        self.assertEqual(user.email, "buyer@example.test")
        self.assertEqual(
            _FakeAsyncClient.request_headers["Authorization"],
            "Bearer valid-access-token",
        )

    async def test_missing_bearer_token_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            await get_current_user(None)

        self.assertEqual(raised.exception.status_code, 401)

    async def test_property_admin_role_comes_from_trusted_metadata(self):
        seeker = AuthenticatedUser(
            id=UUID("123e4567-e89b-12d3-a456-426614174000"),
            app_metadata={"role": "Property Seeker"},
        )
        with self.assertRaises(HTTPException) as raised:
            await get_admin_user(seeker)
        self.assertEqual(raised.exception.status_code, 403)

        admin = AuthenticatedUser(
            id=seeker.id,
            app_metadata={"role": "admin"},
        )
        self.assertIs(await get_admin_user(admin), admin)

    async def test_meeting_uses_verified_identity_not_body_user_id(self):
        verified_user_id = UUID("123e4567-e89b-12d3-a456-426614174000")
        requested_property_id = UUID("123e4567-e89b-12d3-a456-426614174001")
        untrusted_user_id = UUID("123e4567-e89b-12d3-a456-426614174002")
        body = MeetingScheduleRequest.model_validate(
            {
                "property_id": str(requested_property_id),
                "user_id": str(untrusted_user_id),
            }
        )
        verified_user = AuthenticatedUser(id=verified_user_id)

        with patch(
            "app.api.routes.meeting.meeting.schedule_meeting",
            new_callable=AsyncMock,
            return_value=MeetingScheduleResponse(status="completed"),
        ) as schedule_mock:
            await schedule(body, verified_user)

        schedule_mock.assert_awaited_once_with(
            verified_user_id, requested_property_id
        )


if __name__ == "__main__":
    unittest.main()
