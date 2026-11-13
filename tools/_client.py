#!/usr/bin/env python3
"""Shared Sliver client connection helper for standalone tool scripts."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "venv", "lib", "python3.13", "site-packages"))
import sliver

DEFAULT_CONFIG = os.environ.get(
    "SLIVER_CONFIG",
    "/home/kaptaan/C2/sliver/profiles/bot-raspi-5_127.0.0.1.cfg",
)


async def get_client(config_path: str = DEFAULT_CONFIG) -> sliver.SliverClient:
    cfg = sliver.SliverClientConfig.parse_config_file(config_path)
    client = sliver.SliverClient(cfg)
    await client.connect()
    return client


async def interact_session(client, session_id: str):
    session = await client.interact_session(session_id)
    if session is None:
        raise ValueError(f"Session {session_id!r} not found")
    return session


async def interact_beacon(client, beacon_id: str):
    beacon = await client.interact_beacon(beacon_id)
    if beacon is None:
        raise ValueError(f"Beacon {beacon_id!r} not found")
    return beacon
