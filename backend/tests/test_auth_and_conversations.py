"""Tests for FastAPI auth, JWT revocation, conversation ownership, and media endpoints."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_register_login_logout_and_me(backend_env):
    _, client, _ = backend_env

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "learner@example.com",
            "password": "password123",
            "display_name": "Minh",
            "cefr_level": "B1",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "learner@example.com"
    assert data["user"]["cefr_level"] == "B1"
    token = data["access_token"]

    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "learner@example.com",
            "password": "password123",
            "display_name": "Minh",
        },
    )
    assert dup.status_code == 409

    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "password123"},
    )
    assert login.status_code == 200
    login_token = login.json()["access_token"]

    me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {login_token}"})
    assert me.status_code == 200
    assert me.json()["display_name"] == "Minh"

    logout = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {login_token}"})
    assert logout.status_code == 204

    me_after_logout = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {login_token}"})
    assert me_after_logout.status_code == 401

    # Earlier registration token still works until logged out
    me_first = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me_first.status_code == 200


@pytest.mark.asyncio
async def test_conversation_ownership_and_health(backend_env):
    _, client, _ = backend_env

    u1 = (
        await client.post(
            "/api/v1/auth/register",
            json={"email": "u1@example.com", "password": "password123", "display_name": "User 1"},
        )
    ).json()
    u2 = (
        await client.post(
            "/api/v1/auth/register",
            json={"email": "u2@example.com", "password": "password123", "display_name": "User 2"},
        )
    ).json()

    conv = await client.post(
        "/api/v1/conversations",
        json={"title": "Daily Coffee"},
        headers={"Authorization": f"Bearer {u1['access_token']}"},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    # User 2 must not see User 1's conversation
    forbidden = await client.get(
        f"/api/v1/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {u2['access_token']}"},
    )
    assert forbidden.status_code == 404

    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    missing_media = await client.get("/api/v1/media/nonexistent.wav")
    assert missing_media.status_code == 404
